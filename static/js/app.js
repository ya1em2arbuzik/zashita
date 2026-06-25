(function () {
  document.querySelectorAll("[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const message = form.dataset.confirm || "Подтвердите действие.";
      if (!window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  const roleSelect = document.querySelector("[data-role-select]");
  const teacherCodeField = document.querySelector(".teacher-code-field");

  if (roleSelect && teacherCodeField) {
    const updateTeacherCodeVisibility = () => {
      const isTeacher = roleSelect.value === "teacher";
      teacherCodeField.classList.toggle("muted-field", !isTeacher);
      teacherCodeField.querySelector("input").required = isTeacher;
    };

    roleSelect.addEventListener("change", updateTeacherCodeVisibility);
    updateTeacherCodeVisibility();
  }

  const searchInput = document.querySelector("[data-test-search]");
  const testCards = Array.from(document.querySelectorAll("[data-test-card]"));
  const emptySearch = document.querySelector("[data-empty-search]");
  const testsCounter = document.querySelector("[data-tests-counter]");

  if (searchInput && testCards.length) {
    searchInput.addEventListener("input", () => {
      const query = searchInput.value.trim().toLowerCase();
      let visibleCount = 0;

      testCards.forEach((card) => {
        const content = (card.dataset.searchContent || "").toLowerCase();
        const isVisible = !query || content.includes(query);
        card.classList.toggle("hidden", !isVisible);

        if (isVisible) {
          visibleCount += 1;
        }
      });

      if (emptySearch) {
        emptySearch.classList.toggle("hidden", visibleCount > 0);
      }

      if (testsCounter) {
        testsCounter.textContent = visibleCount;
      }
    });
  }

  const testShell = document.querySelector("[data-test-form]");

  if (!testShell) {
    return;
  }

  const form = testShell.querySelector("form");
  const questions = Array.from(testShell.querySelectorAll("[data-question-id]"));
  const progressBar = testShell.querySelector("[data-progress-bar]");
  const status = testShell.querySelector("[data-form-status]");
  const timer = testShell.querySelector("[data-timer]");
  const durationMinutes = Number(testShell.dataset.duration || 0);
  let secondsLeft = durationMinutes * 60;
  let submitted = false;

  function updateProgress() {
    const answered = questions.filter((question) => question.querySelector("input:checked")).length;
    const percent = questions.length ? (answered / questions.length) * 100 : 0;
    progressBar.style.width = `${percent}%`;
  }

  function collectAnswers() {
    return questions.reduce((answers, question) => {
      const checked = question.querySelector("input:checked");
      if (checked) {
        answers[question.dataset.questionId] = Number(checked.value);
      }
      return answers;
    }, {});
  }

  function formatTime(totalSeconds) {
    const minutes = String(Math.floor(totalSeconds / 60)).padStart(2, "0");
    const seconds = String(totalSeconds % 60).padStart(2, "0");
    return `${minutes}:${seconds}`;
  }

  async function submitQuiz(forceSubmit) {
    if (submitted) {
      return;
    }

    const studentName = form.student_name.value.trim();
    const answers = collectAnswers();

    if (!studentName) {
      status.textContent = "Введите ФИО обучающегося.";
      form.student_name.focus();
      return;
    }

    if (!forceSubmit && Object.keys(answers).length !== questions.length) {
      status.textContent = "Ответьте на все вопросы перед завершением теста.";
      return;
    }

    submitted = true;
    status.textContent = "Сохраняем результат...";

    const response = await fetch(form.dataset.submitUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ student_name: studentName, answers }),
    });

    const data = await response.json();

    if (!response.ok) {
      submitted = false;
      status.textContent = data.error || "Не удалось сохранить результат.";
      return;
    }

    window.location.href = data.redirect_url;
  }

  questions.forEach((question) => {
    question.addEventListener("change", (event) => {
      if (event.target.matches("input[type='radio']")) {
        question.querySelectorAll(".answer").forEach((answer) => answer.classList.remove("selected"));
        event.target.closest(".answer").classList.add("selected");
        updateProgress();
      }
    });
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submitQuiz(false);
  });

  if (timer && secondsLeft > 0) {
    timer.textContent = formatTime(secondsLeft);
    window.setInterval(() => {
      secondsLeft -= 1;
      timer.textContent = formatTime(Math.max(secondsLeft, 0));

      if (secondsLeft <= 60) {
        timer.classList.add("is-ending");
      }

      if (secondsLeft <= 0) {
        submitQuiz(true);
      }
    }, 1000);
  }

  updateProgress();
})();
