(() => {
  "use strict";

  const API_BASE = (() => {
    if (window.location.protocol === "http:" || window.location.protocol === "https:") {
      return "";
    }
    return "http://127.0.0.1:8000";
  })();

  const form = document.getElementById("predict-form");
  const submitBtn = document.getElementById("submit-btn");
  const resetBtn = document.getElementById("reset-btn");
  const errorRetryBtn = document.getElementById("error-retry-btn");

  const stateIdle = document.getElementById("state-idle");
  const stateLoading = document.getElementById("state-loading");
  const stateResult = document.getElementById("state-result");
  const stateError = document.getElementById("state-error");

  const scoreNumberEl = document.getElementById("score-number");
  const scoreBandEl = document.getElementById("score-band");
  const scoreContextEl = document.getElementById("score-context");
  const studentNameReadoutEl = document.getElementById("student-name-readout");
  const downloadPdfBtn = document.getElementById("download-pdf-btn");
  const gaugeFill = document.getElementById("gauge-fill");
  const errorLabelEl = document.getElementById("error-label");
  const errorCopyEl = document.getElementById("error-copy");

  let lastSubmittedPayload = null;

  const GAUGE_ARC_LENGTH = 314; // approx pi * r(100)

  // ---------------------------------------------------------
  // Draw tick marks on both gauges (0..10, every 2 units)
  // ---------------------------------------------------------
  function drawTicks() {
    document.querySelectorAll(".gauge-ticks").forEach((g) => {
      g.innerHTML = "";
      const cx = 120, cy = 140, rOuter = 100, rInner = 90;
      for (let i = 0; i <= 10; i += 2) {
        const angle = Math.PI - (i / 10) * Math.PI; // 180deg -> 0deg
        const x1 = cx + rOuter * Math.cos(angle);
        const y1 = cy - rOuter * Math.sin(angle);
        const x2 = cx + rInner * Math.cos(angle);
        const y2 = cy - rInner * Math.sin(angle);
        const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
        line.setAttribute("x1", x1.toFixed(1));
        line.setAttribute("y1", y1.toFixed(1));
        line.setAttribute("x2", x2.toFixed(1));
        line.setAttribute("y2", y2.toFixed(1));
        g.appendChild(line);
      }
    });
  }
  drawTicks();

  // ---------------------------------------------------------
  // Segmented control (stress_level) wiring
  // ---------------------------------------------------------
  const segGroup = document.getElementById("stress_level_group");
  const stressHiddenInput = document.getElementById("stress_level");
  segGroup.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      segGroup.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      stressHiddenInput.value = btn.dataset.value;
      clearFieldError(stressHiddenInput);
    });
  });

  // ---------------------------------------------------------
  // Field-level error helpers
  // ---------------------------------------------------------
  function fieldWrapper(input) {
    return input.closest(".field");
  }

  function setFieldError(input, message) {
    const wrap = fieldWrapper(input);
    if (!wrap) return;
    wrap.classList.add("field-error");
    const msgEl = wrap.querySelector(".error-msg");
    if (msgEl) msgEl.textContent = message;
  }

  function clearFieldError(input) {
    const wrap = fieldWrapper(input);
    if (!wrap) return;
    wrap.classList.remove("field-error");
    const msgEl = wrap.querySelector(".error-msg");
    if (msgEl) msgEl.textContent = "";
  }

  function clearAllErrors() {
    form.querySelectorAll(".field").forEach((f) => f.classList.remove("field-error"));
    form.querySelectorAll(".error-msg").forEach((m) => (m.textContent = ""));
  }

  // ---------------------------------------------------------
  // Client-side validation mirroring the StudentData model
  // ---------------------------------------------------------
  function validate(payload) {
    const errors = [];

    const numericChecks = [
      ["age", 10, 100],
      ["avg_daily_usage_hours", 0, 24],
      ["daily_unlocks", 0, Infinity],
      ["study_hours", 0, 24],
      ["physical_activity_hours", 0, 24],
      ["sleep_hours_per_night", 0, 24],
    ];

    numericChecks.forEach(([key, min, max]) => {
      const input = document.getElementById(key);
      const val = payload[key];
      if (val === "" || val === null || Number.isNaN(val)) {
        errors.push([input, "This field is required."]);
      } else if (val < min || val > max) {
        errors.push([input, `Must be between ${min} and ${max === Infinity ? "0+" : max}.`]);
      }
    });

    ["gender", "country", "academic_level", "most_used_platform", "purpose_of_use"].forEach((key) => {
      const input = document.getElementById(key);
      if (!payload[key] || String(payload[key]).trim() === "") {
        errors.push([input, "This field is required."]);
      }
    });

    const nameInput = document.getElementById("name");
    if (!payload.name || String(payload.name).trim() === "") {
      errors.push([nameInput, "Please enter your name."]);
    }

    if (!payload.stress_level) {
      errors.push([stressHiddenInput, "Pick a stress level."]);
    }

    return errors;
  }

  // ---------------------------------------------------------
  // Gather form data into the exact StudentData shape
  // ---------------------------------------------------------
  function collectPayload() {
    const fd = new FormData(form);
    const getOptionalInt = (key) => {
      const v = fd.get(key);
      return (v !== "" && v !== null && !isNaN(parseInt(v, 10))) ? parseInt(v, 10) : null;
    };

    return {
      name: (fd.get("name") || "").trim(),
      age: fd.get("age") === "" ? NaN : parseInt(fd.get("age"), 10),
      gender: fd.get("gender") || "",
      country: (fd.get("country") || "").trim(),
      academic_level: fd.get("academic_level") || "",
      most_used_platform: fd.get("most_used_platform") || "",
      purpose_of_use: fd.get("purpose_of_use") || "",
      avg_daily_usage_hours: fd.get("avg_daily_usage_hours") === "" ? NaN : parseFloat(fd.get("avg_daily_usage_hours")),
      daily_unlocks: fd.get("daily_unlocks") === "" ? NaN : parseInt(fd.get("daily_unlocks"), 10),
      study_hours: fd.get("study_hours") === "" ? NaN : parseFloat(fd.get("study_hours")),
      physical_activity_hours: fd.get("physical_activity_hours") === "" ? NaN : parseFloat(fd.get("physical_activity_hours")),
      sleep_hours_per_night: fd.get("sleep_hours_per_night") === "" ? NaN : parseFloat(fd.get("sleep_hours_per_night")),
      stress_level: fd.get("stress_level") || "",
      phq4_nervous: getOptionalInt("phq4_nervous"),
      phq4_worry: getOptionalInt("phq4_worry"),
      phq4_pleasure: getOptionalInt("phq4_pleasure"),
      phq4_hopeless: getOptionalInt("phq4_hopeless"),
    };
  }

  // ---------------------------------------------------------
  // PHQ-4 Accordion Toggle
  // ---------------------------------------------------------
  const phq4Toggle = document.getElementById("phq4-toggle");
  const phq4Body = document.getElementById("phq4-body");
  if (phq4Toggle && phq4Body) {
    phq4Toggle.addEventListener("click", () => {
      const isHidden = phq4Body.hidden;
      phq4Body.hidden = !isHidden;
      const badge = phq4Toggle.querySelector(".badge-optional");
      if (badge) badge.textContent = isHidden ? "Close" : "Click to expand";
    });
  }

  // ---------------------------------------------------------
  // UI state switching
  // ---------------------------------------------------------
  function showState(name) {
    const states = {
      idle: stateIdle,
      loading: stateLoading,
      result: stateResult,
      error: stateError,
    };

    Object.entries(states).forEach(([key, el]) => {
      if (!el) return;
      if (key === name) {
        el.hidden = false;
        el.removeAttribute("hidden");
        el.style.display = "flex";
      } else {
        el.hidden = true;
        el.setAttribute("hidden", "");
        el.style.display = "none";
      }
    });
  }

  function setSubmitting(isSubmitting) {
    submitBtn.disabled = isSubmitting;
    submitBtn.classList.toggle("loading", isSubmitting);
  }

  function bandFor(score) {
    if (score < 4.5) {
      return {
        label: "Signal: Elevated Strain",
        context: "Your responses suggest elevated digital and lifestyle strain. Prioritizing rest and screen disconnect is strongly advised.",
      };
    }
    if (score < 7.0) {
      return {
        label: "Signal: Moderate Balance",
        context: "Your rhythm looks fairly steady, with key opportunities to optimize sleep depth and reduce fragmentation.",
      };
    }
    return {
      label: "Signal: Resilient Baseline",
      context: "Your habits point to a resilient, well-buffered daily rhythm with healthy recovery.",
    };
  }

  // ---------------------------------------------------------
  // Render Result & Diagnostics
  // ---------------------------------------------------------
  let activeBaseScore = 5.0;

  function renderResult(data, studentName) {
    const score = data.predicted_mental_health_score;
    activeBaseScore = score;
    const clamped = Math.max(0, Math.min(10, score));
    const bandInfo = bandFor(clamped);

    if (studentNameReadoutEl) {
      studentNameReadoutEl.textContent = studentName ? `Wellness Signal for ${studentName}` : "";
    }
    scoreNumberEl.textContent = score.toFixed(2);
    scoreBandEl.textContent = data.band_label || bandInfo.label;
    scoreContextEl.textContent = data.band_description || bandInfo.context;

    // Animate arc fill
    gaugeFill.style.transition = "none";
    gaugeFill.style.strokeDashoffset = String(GAUGE_ARC_LENGTH);
    requestAnimationFrame(() => {
      gaugeFill.style.transition = "";
      const offset = GAUGE_ARC_LENGTH * (1 - clamped / 10);
      gaugeFill.style.strokeDashoffset = String(offset);
    });

    // 1. Diagnostic Pillars
    const p = data.pillars;
    if (p) {
      const pillarsCont = document.getElementById("pillars-container");
      if (pillarsCont) pillarsCont.hidden = false;

      const setPillar = (idScore, idBar, val) => {
        const sEl = document.getElementById(idScore);
        const bEl = document.getElementById(idBar);
        if (sEl) sEl.textContent = `${val}%`;
        if (bEl) {
          bEl.style.width = `${val}%`;
          if (val < 50) bEl.style.background = "linear-gradient(90deg, #EF4444, #F87171)";
          else if (val < 75) bEl.style.background = "linear-gradient(90deg, #F59E0B, #FBBF24)";
          else bEl.style.background = "linear-gradient(90deg, #10B981, #34D399)";
        }
      };

      setPillar("pillar-sleep-score", "pillar-sleep-bar", p.sleep_circadian_index);
      setPillar("pillar-digital-score", "pillar-digital-bar", p.digital_balance_index);
      setPillar("pillar-physical-score", "pillar-physical-bar", p.physical_vitality_index);
      setPillar("pillar-cognitive-score", "pillar-cognitive-bar", p.cognitive_academic_index);
    }

    // 2. Risk & Protective Flags
    const flagsCont = document.getElementById("flags-container");
    const risksGroup = document.getElementById("risks-group");
    const risksChips = document.getElementById("risks-chips");
    const strengthsGroup = document.getElementById("strengths-group");
    const strengthsChips = document.getElementById("strengths-chips");

    if (flagsCont) {
      flagsCont.hidden = false;
      if (data.risk_flags && data.risk_flags.length > 0 && risksGroup && risksChips) {
        risksGroup.hidden = false;
        risksChips.innerHTML = data.risk_flags.map(f => `<span class="flag-chip risk">${f}</span>`).join("");
      } else if (risksGroup) {
        risksGroup.hidden = true;
      }

      if (data.protective_strengths && data.protective_strengths.length > 0 && strengthsGroup && strengthsChips) {
        strengthsGroup.hidden = false;
        strengthsChips.innerHTML = data.protective_strengths.map(s => `<span class="flag-chip strength">${s}</span>`).join("");
      } else if (strengthsGroup) {
        strengthsGroup.hidden = true;
      }
    }

    // 3. Initialize What-If Habit Optimizer
    initSimulator(score);

    // 4. Save to History Timeline
    saveToHistory(studentName, score, data.band_label || bandInfo.label);

    showState("result");
    setTimeout(() => {
      document.getElementById("results-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 60);
  }

  // ---------------------------------------------------------
  // Habit Optimizer / Simulator Logic
  // ---------------------------------------------------------
  let simListenersAttached = false;
  function initSimulator(baseScore) {
    const simCard = document.getElementById("simulator-card");
    if (!simCard) return;
    simCard.hidden = false;
    simCard.style.display = "";

    const sleepR = document.getElementById("sim-sleep-range");
    const screenR = document.getElementById("sim-screen-range");
    const exerciseR = document.getElementById("sim-exercise-range");

    if (sleepR) sleepR.value = 0;
    if (screenR) screenR.value = 0;
    if (exerciseR) exerciseR.value = 0;

    function updateSim() {
      const dSleep = parseFloat(sleepR?.value || 0);
      const dScreen = parseFloat(screenR?.value || 0);
      const dExercise = parseInt(exerciseR?.value || 0, 10);

      const sleepValEl = document.getElementById("sim-sleep-val");
      const screenValEl = document.getElementById("sim-screen-val");
      const exerciseValEl = document.getElementById("sim-exercise-val");
      if (sleepValEl) sleepValEl.textContent = `+${dSleep.toFixed(1)} hrs`;
      if (screenValEl) screenValEl.textContent = `-${dScreen.toFixed(1)} hrs`;
      if (exerciseValEl) exerciseValEl.textContent = `+${dExercise} mins`;

      const boost = (dSleep * 0.42) + (dScreen * 0.35) + ((dExercise / 60) * 0.40);
      const projected = Math.min(9.95, baseScore + boost);

      const badge = document.getElementById("sim-badge");
      if (badge) badge.textContent = `+${boost.toFixed(2)} Boost`;

      const target = document.getElementById("sim-target-score");
      if (target) target.textContent = `${projected.toFixed(2)} / 10`;
    }

    if (!simListenersAttached) {
      [sleepR, screenR, exerciseR].forEach(r => r?.addEventListener("input", updateSim));
      simListenersAttached = true;
    }
    updateSim();
  }

  // ---------------------------------------------------------
  // Assessment History (localStorage)
  // ---------------------------------------------------------
  function saveToHistory(name, score, band) {
    try {
      const history = JSON.parse(localStorage.getItem("mhs_history") || "[]");
      const record = {
        name: name || "Student",
        score: score.toFixed(2),
        band: band,
        timestamp: new Date().toLocaleDateString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
      };
      history.unshift(record);
      if (history.length > 5) history.pop();
      localStorage.setItem("mhs_history", JSON.stringify(history));
      renderHistory();
    } catch (e) {}
  }

  function renderHistory() {
    const card = document.getElementById("history-card");
    const timeline = document.getElementById("history-timeline");
    if (!card || !timeline) return;

    try {
      const history = JSON.parse(localStorage.getItem("mhs_history") || "[]");
      if (history.length === 0) {
        card.hidden = true;
        return;
      }
      card.hidden = false;
      timeline.innerHTML = history.map(item => {
        let pillClass = "moderate";
        const num = parseFloat(item.score);
        if (num >= 7.0) pillClass = "strong";
        else if (num < 4.5) pillClass = "strained";

        return `
          <div class="history-row">
            <span class="history-date">${item.timestamp} &bull; ${item.name}</span>
            <span class="history-score-pill ${pillClass}">${item.score} / 10</span>
          </div>
        `;
      }).join("");
    } catch (e) {
      card.hidden = true;
    }
  }

  document.getElementById("history-clear-btn")?.addEventListener("click", () => {
    localStorage.removeItem("mhs_history");
    renderHistory();
  });

  function renderError(label, copy) {
    errorLabelEl.textContent = label;
    errorCopyEl.textContent = copy;
    showState("error");
  }

  // ---------------------------------------------------------
  // Parse FastAPI / Pydantic 422 error responses into
  // field-level messages where possible
  // ---------------------------------------------------------
  function applyServerValidationErrors(detail) {
    if (!Array.isArray(detail)) return false;
    let matched = false;
    detail.forEach((err) => {
      const field = Array.isArray(err.loc) ? err.loc[err.loc.length - 1] : null;
      const input = field ? document.getElementById(field) : null;
      const target = field === "stress_level" ? stressHiddenInput : input;
      if (target) {
        setFieldError(target, err.msg || "Invalid value.");
        matched = true;
      }
    });
    return matched;
  }

  // ---------------------------------------------------------
  // Submit handler
  // ---------------------------------------------------------
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAllErrors();

    const payload = collectPayload();
    const clientErrors = validate(payload);

    if (clientErrors.length > 0) {
      clientErrors.forEach(([input, msg]) => input && setFieldError(input, msg));
      clientErrors[0][0]?.focus?.();
      return;
    }

    setSubmitting(true);
    showState("loading");

    try {
      const res = await fetch(`${API_BASE}/predict`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (res.status === 422) {
        const body = await res.json().catch(() => null);
        const matched = body && applyServerValidationErrors(body.detail);
        renderError(
          "Check your inputs",
          matched
            ? "The API rejected a few fields — details are marked on the form."
            : "The API rejected this submission. Please review your inputs and try again."
        );
        return;
      }

      if (!res.ok) {
        let detailMsg = `The API responded with status ${res.status}.`;
        const body = await res.json().catch(() => null);
        if (body && typeof body.detail === "string") detailMsg = body.detail;
        renderError("Prediction failed", detailMsg);
        return;
      }

      const data = await res.json();
      if (typeof data.predicted_mental_health_score !== "number") {
        renderError("Unexpected response", "The API responded, but the score was missing or malformed.");
        return;
      }

      lastSubmittedPayload = payload;
      renderResult(data, payload.name);
    } catch (err) {
      renderError(
        "Can't reach the server",
        `Couldn't connect to backend server. Make sure uvicorn is running and reachable.`
      );
    } finally {
      setSubmitting(false);
    }
  });

  // ---------------------------------------------------------
  // Download PDF Report Handler
  // ---------------------------------------------------------
  if (downloadPdfBtn) {
    downloadPdfBtn.addEventListener("click", async () => {
      const payload = lastSubmittedPayload || collectPayload();
      if (!payload || !payload.name) {
        alert("Please submit the form to generate your report first.");
        return;
      }

      downloadPdfBtn.disabled = true;
      downloadPdfBtn.classList.add("loading");

      try {
        const res = await fetch(`${API_BASE}/download-pdf`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });

        if (!res.ok) {
          throw new Error(`Failed to generate PDF: ${res.status}`);
        }

        const blob = await res.blob();
        const blobUrl = window.URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.style.display = "none";
        link.href = blobUrl;
        const safeName = (payload.name || "Student").replace(/[^a-zA-Z0-9_\-]/g, "_");
        link.download = `Mental_Health_Report_${safeName}.pdf`;
        document.body.appendChild(link);
        link.click();

        setTimeout(() => {
          window.URL.revokeObjectURL(blobUrl);
          link.remove();
        }, 200);
      } catch (err) {
        alert("Unable to generate the PDF report right now. Please ensure the backend is running.");
      } finally {
        downloadPdfBtn.disabled = false;
        downloadPdfBtn.classList.remove("loading");
      }
    });
  }

  // live-clear errors as the user edits
  form.querySelectorAll("input, select").forEach((el) => {
    el.addEventListener("input", () => clearFieldError(el));
    el.addEventListener("change", () => clearFieldError(el));
  });

  resetBtn.addEventListener("click", () => {
    showState("idle");
    document.querySelector(".form-panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  errorRetryBtn.addEventListener("click", () => {
    showState("idle");
    document.querySelector(".form-panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  // ---------------------------------------------------------
  // Theme Toggle
  // ---------------------------------------------------------
  const themeToggleBtn = document.getElementById("theme-toggle");
  const themeToggleText = themeToggleBtn?.querySelector(".theme-toggle-text");

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("theme", theme);
    if (themeToggleText) {
      themeToggleText.textContent = theme === "dark" ? "Light mode" : "Dark mode";
    }
  }

  const initialTheme = document.documentElement.getAttribute("data-theme") || "light";
  applyTheme(initialTheme);

  if (themeToggleBtn) {
    themeToggleBtn.addEventListener("click", () => {
      const active = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
      applyTheme(active === "dark" ? "light" : "dark");
    });
  }

  // ---------------------------------------------------------
  // Quick Presets
  // ---------------------------------------------------------
  function setFieldValue(id, val) {
    const el = document.getElementById(id);
    if (el) {
      el.value = val;
      clearFieldError(el);
    }
  }

  function setStressValue(val) {
    segGroup.querySelectorAll(".seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.value === val);
    });
    stressHiddenInput.value = val;
    clearFieldError(stressHiddenInput);
  }

  document.getElementById("preset-balanced")?.addEventListener("click", () => {
    setFieldValue("name", "Alex Morgan");
    setFieldValue("age", 21);
    setFieldValue("gender", "Male");
    setFieldValue("country", "India");
    setFieldValue("academic_level", "Undergraduate");
    setFieldValue("most_used_platform", "Instagram");
    setFieldValue("purpose_of_use", "Entertainment");
    setFieldValue("avg_daily_usage_hours", 3.5);
    setFieldValue("daily_unlocks", 45);
    setFieldValue("study_hours", 5.0);
    setFieldValue("physical_activity_hours", 1.5);
    setFieldValue("sleep_hours_per_night", 7.5);
    setStressValue("Medium");
  });

  document.getElementById("preset-stressed")?.addEventListener("click", () => {
    setFieldValue("name", "Sam Rivera");
    setFieldValue("age", 20);
    setFieldValue("gender", "Female");
    setFieldValue("country", "USA");
    setFieldValue("academic_level", "Undergraduate");
    setFieldValue("most_used_platform", "TikTok");
    setFieldValue("purpose_of_use", "Entertainment");
    setFieldValue("avg_daily_usage_hours", 8.0);
    setFieldValue("daily_unlocks", 110);
    setFieldValue("study_hours", 3.0);
    setFieldValue("physical_activity_hours", 0.5);
    setFieldValue("sleep_hours_per_night", 4.5);
    setStressValue("Very High");
  });

  // Set initial state cleanly on load
  showState("idle");

  // Render initial history if present
  renderHistory();
})();
