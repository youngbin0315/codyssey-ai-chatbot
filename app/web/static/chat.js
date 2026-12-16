const chatForms = document.querySelectorAll("[data-chat-submit]");
const chatButtons = document.querySelectorAll("[data-chat-submit] button[type=submit]");
const questionInput = document.getElementById("question");
const chatSubmitStatus = document.getElementById("chat-submit-status");
let submitting = false;

function setSubmitting(value) {
  submitting = value;
  questionInput.readOnly = value;
  for (const button of chatButtons) {
    button.disabled = value;
  }
  chatSubmitStatus.textContent = value ? "답변을 기다리는 중이에요…" : "";
}

for (const form of chatForms) {
  form.addEventListener("submit", (event) => {
    if (submitting) {
      event.preventDefault();
      return;
    }
    setSubmitting(true);
  });
}

window.addEventListener("pageshow", () => setSubmitting(false));
