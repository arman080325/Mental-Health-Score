import os
import io
import re
from datetime import datetime
import joblib
import pandas as pd
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from typing import Literal
from fastapi.middleware.cors import CORSMiddleware

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, KeepTogether
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

model = joblib.load('Mental_Health_Model.pkl')
top_countries = ['Other','India','USA','Canada','Australia','UK','Germany','Mexico','Turkey','France']

app = FastAPI(title="Mental Health Signal API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# Pydantic Model with Student Name and optional PHQ-4 screener
class StudentData(BaseModel):
    name                    : str = "Student"
    age                     : int = Field(..., ge=10, le=100)
    gender                  : Literal['Male', 'Female']
    country                 : str
    academic_level          : Literal['Undergraduate', 'Graduate', 'High School']
    most_used_platform      : Literal['Facebook', 'LinkedIn', 'Instagram', 'Snapchat','Twitter','YouTube', 'TikTok', 'LINE', 'KakaoTalk', 'VKontakte', 'WhatsApp','WeChat']
    purpose_of_use          : Literal['Networking', 'Education', 'Entertainment', 'News']
    avg_daily_usage_hours   : float = Field(..., ge=0, le=24)
    daily_unlocks           : int   = Field(..., ge=0)
    study_hours             : float = Field(..., ge=0, le=24)
    physical_activity_hours : float = Field(..., ge=0, le=24)
    sleep_hours_per_night   : float = Field(..., ge=0, le=24)
    stress_level            : Literal['Medium', 'Low', 'Very High', 'High']
    # Optional PHQ-4 screener items (0-3 each)
    phq4_nervous            : int | None = Field(default=None, ge=0, le=3)
    phq4_worry              : int | None = Field(default=None, ge=0, le=3)
    phq4_pleasure           : int | None = Field(default=None, ge=0, le=3)
    phq4_hopeless           : int | None = Field(default=None, ge=0, le=3)


class DiagnosticPillars(BaseModel):
    sleep_circadian_index: int
    digital_balance_index: int
    physical_vitality_index: int
    cognitive_academic_index: int


# Describe what we send back
class PredictionResponse(BaseModel):
    name: str = "Student"
    predicted_mental_health_score: float
    band_label: str
    band_description: str
    pillars: DiagnosticPillars
    risk_flags: list[str]
    protective_strengths: list[str]
    phq4_summary: dict | None = None


def compute_diagnostics(data: StudentData, score: float) -> dict:
    # 1. Sleep & Circadian Rhythm Index (0-100)
    sleep_raw = (data.sleep_hours_per_night / 8.0) * 85
    if data.sleep_hours_per_night >= 7.0 and data.sleep_hours_per_night <= 9.0:
        sleep_raw += 15
    elif data.sleep_hours_per_night < 5.5:
        sleep_raw -= 20
    if data.daily_unlocks > 80:
        sleep_raw -= 10
    sleep_score = int(max(15, min(100, round(sleep_raw))))

    # 2. Digital Balance & Attention Index (0-100)
    screen_comp = max(10, 100 - (data.avg_daily_usage_hours - 2.0) * 11)
    unlock_comp = max(10, 100 - (data.daily_unlocks / 100.0) * 35)
    purpose_bonus = 10 if data.purpose_of_use in ['Education', 'Networking'] else 0
    digital_score = int(max(15, min(100, round(0.6 * screen_comp + 0.4 * unlock_comp + purpose_bonus))))

    # 3. Physical Vitality & Resilience Index (0-100)
    activity_comp = (data.physical_activity_hours / 1.5) * 80 + 20
    if data.physical_activity_hours >= 1.0:
        activity_comp += 10
    physical_score = int(max(15, min(100, round(activity_comp))))

    # 4. Cognitive & Academic Load Index (0-100)
    stress_map = {'Low': 92, 'Medium': 75, 'High': 48, 'Very High': 28}
    stress_comp = stress_map.get(data.stress_level, 70)
    study_balance = 85 if 3.0 <= data.study_hours <= 6.5 else (60 if data.study_hours < 2.0 else 65)
    cognitive_score = int(max(15, min(100, round(0.6 * stress_comp + 0.4 * study_balance))))

    # Risk Flags
    risk_flags = []
    if data.sleep_hours_per_night < 6.0:
        risk_flags.append(f"Sleep Deficit: {data.sleep_hours_per_night:.1f} hrs/night (<6h threshold)")
    if data.avg_daily_usage_hours > 5.5:
        risk_flags.append(f"High Screen Exposure: {data.avg_daily_usage_hours:.1f} hrs/day")
    if data.daily_unlocks > 75:
        risk_flags.append(f"Frequent Phone Fragmentation: {data.daily_unlocks} unlocks/day")
    if data.physical_activity_hours < 0.6:
        risk_flags.append(f"Low Physical Exercise: {data.physical_activity_hours:.1f} hrs/day (<40 mins)")
    if data.stress_level in ['High', 'Very High']:
        risk_flags.append(f"Elevated Perceived Stress: {data.stress_level}")

    # Protective Strengths
    protective_strengths = []
    if 7.0 <= data.sleep_hours_per_night <= 9.0:
        protective_strengths.append(f"Restorative Sleep Baseline: {data.sleep_hours_per_night:.1f} hrs/night")
    if data.physical_activity_hours >= 1.0:
        protective_strengths.append(f"Active Cardiovascular Exercise: {data.physical_activity_hours:.1f} hrs/day")
    if data.avg_daily_usage_hours <= 4.0:
        protective_strengths.append(f"Moderate Screen Usage: {data.avg_daily_usage_hours:.1f} hrs/day")
    if data.daily_unlocks <= 50:
        protective_strengths.append(f"Controlled Device Checking: {data.daily_unlocks} unlocks/day")
    if data.purpose_of_use in ['Education', 'Networking']:
        protective_strengths.append(f"Constructive Platform Purpose ({data.purpose_of_use})")

    # Optional PHQ-4 processing
    phq4_data = None
    if all(x is not None for x in [data.phq4_nervous, data.phq4_worry, data.phq4_pleasure, data.phq4_hopeless]):
        anx_score = data.phq4_nervous + data.phq4_worry
        dep_score = data.phq4_pleasure + data.phq4_hopeless
        total_phq4 = anx_score + dep_score

        if total_phq4 <= 2:
            tier = "Normal / Minimal"
        elif total_phq4 <= 5:
            tier = "Mild Psychological Distress"
        elif total_phq4 <= 8:
            tier = "Moderate Psychological Distress"
        else:
            tier = "Severe Psychological Distress"

        phq4_data = {
            "total_score": total_phq4,
            "anxiety_subscale": anx_score,
            "depression_subscale": dep_score,
            "category": tier
        }

    # Band interpretation
    if score >= 7.0:
        band_label = "Resilient Baseline"
        band_desc = "Your daily habits point to a resilient, well-buffered behavioral rhythm."
    elif score >= 4.5:
        band_label = "Moderate Balance"
        band_desc = "Your rhythm is fairly steady, with actionable opportunities to optimize sleep & screen balance."
    else:
        band_label = "Elevated Strain"
        band_desc = "Your behavioral markers indicate significant strain and fatigue load. Prioritizing rest is recommended."

    return {
        "pillars": {
            "sleep_circadian_index": sleep_score,
            "digital_balance_index": digital_score,
            "physical_vitality_index": physical_score,
            "cognitive_academic_index": cognitive_score,
        },
        "risk_flags": risk_flags,
        "protective_strengths": protective_strengths,
        "phq4_summary": phq4_data,
        "band_label": band_label,
        "band_description": band_desc
    }


def generate_pdf_report(data: StudentData, score: float) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36
    )

    styles = getSampleStyleSheet()

    # Custom styles
    brand_style = ParagraphStyle(
        'BrandHeader',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=18,
        leading=22,
        textColor=colors.HexColor('#163D33')
    )
    subtitle_style = ParagraphStyle(
        'BrandSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=10,
        leading=13,
        textColor=colors.HexColor('#4A5850')
    )
    section_style = ParagraphStyle(
        'SectionH',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=12,
        leading=15,
        textColor=colors.HexColor('#163D33'),
        spaceBefore=10,
        spaceAfter=6
    )
    body_style = ParagraphStyle(
        'BodyP',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor('#222B27')
    )
    bullet_style = ParagraphStyle(
        'BulletP',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9,
        leading=13,
        textColor=colors.HexColor('#2A3831'),
        leftIndent=12
    )
    disclaimer_style = ParagraphStyle(
        'DisclaimerP',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=8,
        leading=11,
        textColor=colors.HexColor('#5B6962')
    )

    story = []

    # 1. Header Banner
    story.append(Paragraph("MENTAL HEALTH SIGNAL &bull; STUDENT WELLNESS REPORT", brand_style))
    story.append(Paragraph(f"Behavioral &amp; Digital Habit Analytics &bull; Generated on {datetime.now().strftime('%B %d, %Y at %I:%M %p')}", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#21594A'), spaceBefore=8, spaceAfter=12))

    # 2. Student Profile Table
    profile_data = [
        [
            Paragraph("<b>Student Name:</b>", body_style),
            Paragraph(str(data.name or "Student"), body_style),
            Paragraph("<b>Assessment Date:</b>", body_style),
            Paragraph(datetime.now().strftime("%Y-%m-%d"), body_style)
        ],
        [
            Paragraph("<b>Age / Gender:</b>", body_style),
            Paragraph(f"{data.age} yrs &bull; {data.gender}", body_style),
            Paragraph("<b>Academic Level:</b>", body_style),
            Paragraph(str(data.academic_level), body_style)
        ],
        [
            Paragraph("<b>Country:</b>", body_style),
            Paragraph(str(data.country), body_style),
            Paragraph("<b>Evaluation Model:</b>", body_style),
            Paragraph("RandomForest Regressor (Pipeline v1.9)", body_style)
        ]
    ]

    profile_table = Table(profile_data, colWidths=[105, 165, 115, 155])
    profile_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#F4F7F4')),
        ('BOX', (0,0), (-1,-1), 0.5, colors.HexColor('#D6DED5')),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor('#E2E8E1')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('RIGHTPADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(profile_table)
    story.append(Spacer(1, 12))

    # 3. Overall Score Card
    if score >= 7.0:
        band_name = "STRONG &bull; RESILIENT BASELINE"
        band_desc = "Habit patterns point to a well-supported, protective baseline with adequate restorative balance."
        band_color = colors.HexColor('#21594A')
        card_bg = colors.HexColor('#E8F5E9')
    elif score >= 4.5:
        band_name = "BALANCED &bull; MODERATE LOAD"
        band_desc = "Rhythm looks fairly steady with manageable digital load, but has clear room to recover and optimize rest."
        band_color = colors.HexColor('#C97C3B')
        card_bg = colors.HexColor('#FFF8E1')
    else:
        band_name = "ELEVATED STRAIN &bull; ATTENTION RECOMMENDED"
        band_desc = "Responses suggest elevated lifestyle and digital strain. Prioritizing consistent sleep and screen disconnect is strongly advised."
        band_color = colors.HexColor('#D9534F')
        card_bg = colors.HexColor('#FFEBEE')

    score_box_data = [
        [
            Paragraph(f"<font size='24'><b>{score:.2f}</b></font><font size='13'> / 10</font>", ParagraphStyle('ScoreBig', parent=body_style, textColor=band_color, fontName='Helvetica-Bold')),
            Paragraph(f"<b>Status: {band_name}</b><br/>{band_desc}", body_style)
        ]
    ]
    score_table = Table(score_box_data, colWidths=[130, 410])
    score_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), card_bg),
        ('BOX', (0,0), (-1,-1), 1, band_color),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LEFTPADDING', (0,0), (-1,-1), 12),
        ('RIGHTPADDING', (0,0), (-1,-1), 12),
    ]))
    story.append(score_table)
    story.append(Spacer(1, 10))

    # 4. Behavioral & Lifestyle Rhythm Table
    story.append(Paragraph("Reported Behavioral &amp; Digital Metrics", section_style))

    metrics_data = [
        [
            Paragraph("<b>Parameter</b>", body_style),
            Paragraph("<b>Reported Value</b>", body_style),
            Paragraph("<b>Reference Benchmark</b>", body_style),
            Paragraph("<b>Status Analysis</b>", body_style)
        ],
        [
            Paragraph("Sleep Duration", body_style),
            Paragraph(f"{data.sleep_hours_per_night:.1f} hrs / night", body_style),
            Paragraph("7.0 &ndash; 9.0 hrs / night", body_style),
            Paragraph("Optimal Rest" if data.sleep_hours_per_night >= 7.0 else "Sleep Deficit (<7 hrs)", body_style)
        ],
        [
            Paragraph("Daily Screen Time", body_style),
            Paragraph(f"{data.avg_daily_usage_hours:.1f} hrs / day", body_style),
            Paragraph("< 4.0 hrs / day", body_style),
            Paragraph("Healthy Exposure" if data.avg_daily_usage_hours <= 4.0 else "High Screen Exposure", body_style)
        ],
        [
            Paragraph("Daily Phone Unlocks", body_style),
            Paragraph(f"{data.daily_unlocks} unlocks", body_style),
            Paragraph("< 60 unlocks / day", body_style),
            Paragraph("Controlled" if data.daily_unlocks <= 60 else "Frequent Fragmentations", body_style)
        ],
        [
            Paragraph("Daily Study Hours", body_style),
            Paragraph(f"{data.study_hours:.1f} hrs / day", body_style),
            Paragraph("3.0 &ndash; 6.0 hrs / day", body_style),
            Paragraph("Active Study Routine", body_style)
        ],
        [
            Paragraph("Physical Activity", body_style),
            Paragraph(f"{data.physical_activity_hours:.1f} hrs / day", body_style),
            Paragraph("&ge; 1.0 hr / day", body_style),
            Paragraph("Active" if data.physical_activity_hours >= 1.0 else "Sedentary Tendency (<1 hr)", body_style)
        ],
        [
            Paragraph("Most Used Platform", body_style),
            Paragraph(f"{data.most_used_platform} ({data.purpose_of_use})", body_style),
            Paragraph("Education / Networking", body_style),
            Paragraph("Balanced" if data.purpose_of_use in ['Education', 'Networking'] else "Recreational Load", body_style)
        ],
        [
            Paragraph("Perceived Stress", body_style),
            Paragraph(str(data.stress_level), body_style),
            Paragraph("Low &ndash; Medium", body_style),
            Paragraph("Manageable" if data.stress_level in ['Low', 'Medium'] else "Elevated Cortisol Risk", body_style)
        ]
    ]

    metrics_table = Table(metrics_data, colWidths=[120, 120, 140, 160])
    metrics_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#21594A')),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('BOTTOMPADDING', (0,0), (-1,0), 6),
        ('TOPPADDING', (0,0), (-1,0), 6),
        ('BACKGROUND', (0,1), (-1,-1), colors.HexColor('#FFFFFF')),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.HexColor('#FFFFFF'), colors.HexColor('#F8FAF9')]),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#D6DED5')),
        ('TOPPADDING', (0,1), (-1,-1), 4),
        ('BOTTOMPADDING', (0,1), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(metrics_table)
    story.append(Spacer(1, 10))

    # 5. Diagnostic Health Pillars
    diag = compute_diagnostics(data, score)
    p = diag["pillars"]
    story.append(Paragraph("Diagnostic Wellness Pillars (Index 0–100)", section_style))

    def pillar_status(val):
        if val >= 75: return "Optimal Baseline"
        if val >= 50: return "Moderate Buffer"
        return "Critical Strain"

    pillar_data = [
        [
            Paragraph(f"<b>Sleep &amp; Circadian Index:</b> {p['sleep_circadian_index']}/100", body_style),
            Paragraph(f"Status: <b>{pillar_status(p['sleep_circadian_index'])}</b>", body_style)
        ],
        [
            Paragraph(f"<b>Digital Balance Index:</b> {p['digital_balance_index']}/100", body_style),
            Paragraph(f"Status: <b>{pillar_status(p['digital_balance_index'])}</b>", body_style)
        ],
        [
            Paragraph(f"<b>Physical Vitality Index:</b> {p['physical_vitality_index']}/100", body_style),
            Paragraph(f"Status: <b>{pillar_status(p['physical_vitality_index'])}</b>", body_style)
        ],
        [
            Paragraph(f"<b>Cognitive Load Index:</b> {p['cognitive_academic_index']}/100", body_style),
            Paragraph(f"Status: <b>{pillar_status(p['cognitive_academic_index'])}</b>", body_style)
        ],
    ]
    pt = Table(pillar_data, colWidths=[270, 270])
    pt.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#F4F7F4')),
        ('BOX', (0,0), (-1,-1), 0.5, colors.HexColor('#D6DED5')),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor('#E2E8E1')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('RIGHTPADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(pt)
    story.append(Spacer(1, 10))

    # 6. Risk Flags & Protective Factors
    if diag["risk_flags"] or diag["protective_strengths"]:
        story.append(Paragraph("Identified Behavioral Flags &amp; Protective Strengths", section_style))
        for rf in diag["risk_flags"]:
            story.append(Paragraph(f"&bull; <font color='#D9534F'><b>[Risk Flag]</b></font> {rf}", bullet_style))
            story.append(Spacer(1, 2))
        for ps in diag["protective_strengths"]:
            story.append(Paragraph(f"&bull; <font color='#21594A'><b>[Protective Strength]</b></font> {ps}", bullet_style))
            story.append(Spacer(1, 2))
        story.append(Spacer(1, 8))

    # Optional PHQ-4 screener section
    if diag["phq4_summary"]:
        phq = diag["phq4_summary"]
        story.append(Paragraph("Clinical Pulse: PHQ-4 Psychological Screener Summary", section_style))
        story.append(Paragraph(f"Total PHQ-4 Score: <b>{phq['total_score']} / 12</b> &bull; Severity Classification: <b>{phq['category']}</b> (Anxiety: {phq['anxiety_subscale']}/6 &bull; Depression: {phq['depression_subscale']}/6)", body_style))
        story.append(Spacer(1, 8))

    # 7. Actionable 14-Day Wellness Plan
    story.append(Paragraph("14-Day Actionable Student Wellness Protocol", section_style))
    roadmap_items = [
        "<b>Days 1–4 (Sleep Stabilization):</b> Anchor your wake-up time within a 30-minute window every morning. Cease high-contrast phone scrolling 45 minutes before sleep.",
        "<b>Days 5–9 (Digital Hygiene & Pacing):</b> Utilize the Pomodoro method (25m study / 5m screen-free pause). Silence non-urgent push notifications during deep study blocks.",
        "<b>Days 10–14 (Vitality & Stress Buffering):</b> Integrate a brisk 25-minute walk or workout session before 5 PM to optimize daytime adenosine buildup and sleep depth."
    ]
    for item in roadmap_items:
        story.append(Paragraph(f"&bull; {item}", bullet_style))
        story.append(Spacer(1, 3))
    story.append(Spacer(1, 8))

    # 8. Clinical Disclaimer & Crisis Helplines
    story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor('#D6DED5'), spaceBefore=4, spaceAfter=6))
    story.append(Paragraph("<b>Notice &amp; Disclaimer:</b> This report is generated by a behavioral machine learning analytics model based on self-reported inputs. It is created solely for informational, wellness-tracking, and academic awareness purposes. It does NOT substitute for professional psychological evaluation, therapy, or medical diagnosis.", disclaimer_style))
    story.append(Spacer(1, 4))
    story.append(Paragraph("<b>Confidential Support Helplines:</b> If you are facing severe emotional distress or burnout, confidential support is available 24/7:<br/>&bull; <b>India:</b> Tele-MANAS (14416 / 1800-891-4416) &bull; KIRAN (1800-599-0019)<br/>&bull; <b>USA / Canada:</b> Suicide &amp; Crisis Lifeline (988) &bull; Crisis Text Line (Text HOME to 741741)<br/>&bull; <b>UK:</b> NHS 111 Mental Health Option &bull; Shout Crisis Line (Text SHOUT to 85258)", disclaimer_style))

    doc.build(story)
    return buffer.getvalue()


@app.get('/')
def home(request: Request):
    accept = request.headers.get("accept", "")
    if "application/json" in accept and "text/html" not in accept:
        return {'message': 'Welcome to Sheryians AI School Guys'}
    if os.path.exists("index.html"):
        return FileResponse("index.html")
    return {'message': 'Welcome to Sheryians AI School Guys'}


@app.get('/style.css')
def serve_css():
    if os.path.exists("style.css"):
        return FileResponse("style.css", media_type="text/css")
    return JSONResponse(status_code=404, content={"detail": "Not found"})


@app.get('/script.js')
def serve_js():
    if os.path.exists("script.js"):
        return FileResponse("script.js", media_type="application/javascript")
    return JSONResponse(status_code=404, content={"detail": "Not found"})


@app.post('/predict', response_model=PredictionResponse)
def predict(data: StudentData):
    country_group = data.country if data.country in top_countries else "Other"

    input_row = pd.DataFrame([{
        'Age'                       : data.age,
        'Gender'                    : data.gender,
        'Country'                   : data.country,
        'Academic_Level'            : data.academic_level,
        'Most_Used_Platform'        : data.most_used_platform,
        'Purpose_Of_Use'            : data.purpose_of_use,
        'Avg_Daily_Usage_Hours'     : data.avg_daily_usage_hours,
        'Daily_Unlocks'             : data.daily_unlocks,
        'Study_Hours'               : data.study_hours,
        'Physical_Activity_Hours'   : data.physical_activity_hours,
        'Sleep_Hours_Per_Night'     : data.sleep_hours_per_night,
        'Stress_Level'              : data.stress_level,
        'Grouped_country'           : country_group
    }])

    prediction = round(float(model.predict(input_row)[0]), 2)
    diag = compute_diagnostics(data, prediction)

    return PredictionResponse(
        name=data.name or "Student",
        predicted_mental_health_score=prediction,
        band_label=diag["band_label"],
        band_description=diag["band_description"],
        pillars=DiagnosticPillars(**diag["pillars"]),
        risk_flags=diag["risk_flags"],
        protective_strengths=diag["protective_strengths"],
        phq4_summary=diag["phq4_summary"]
    )


@app.post('/download-pdf')
def download_pdf(data: StudentData):
    country_group = data.country if data.country in top_countries else "Other"

    input_row = pd.DataFrame([{
        'Age'                       : data.age,
        'Gender'                    : data.gender,
        'Country'                   : data.country,
        'Academic_Level'            : data.academic_level,
        'Most_Used_Platform'        : data.most_used_platform,
        'Purpose_Of_Use'            : data.purpose_of_use,
        'Avg_Daily_Usage_Hours'     : data.avg_daily_usage_hours,
        'Daily_Unlocks'             : data.daily_unlocks,
        'Study_Hours'               : data.study_hours,
        'Physical_Activity_Hours'   : data.physical_activity_hours,
        'Sleep_Hours_Per_Night'     : data.sleep_hours_per_night,
        'Stress_Level'              : data.stress_level,
        'Grouped_country'           : country_group
    }])

    prediction = round(float(model.predict(input_row)[0]), 2)
    pdf_bytes = generate_pdf_report(data, prediction)

    # Sanitize name for filename
    safe_name = re.sub(r'[^a-zA-Z0-9_\-]', '_', (data.name or "Student").strip())
    filename = f"Mental_Health_Report_{safe_name}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )
