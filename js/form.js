// Emails each appointment request to EMAIL through FormSubmit (formsubmit.co).
// The first request triggers a confirmation email to EMAIL. Requests arrive
// only after someone clicks the link in it.
const EMAIL = "contact@mscmobilemechanics.com";
const PHONE = "(813)\u00a0557-3022";

const form = document.getElementById("request");
const sent = document.getElementById("sent");
const button = form.querySelector("button");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const request = Object.fromEntries(new FormData(form));
  button.disabled = true;
  button.textContent = "Sending…";
  sent.textContent = "";
  try {
    const reply = await fetch(`https://formsubmit.co/ajax/${EMAIL}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        ...request,
        _subject: `Appointment request from ${request.Name}`,
        _replyto: request.Email,
        _template: "table",
      }),
    });
    const result = await reply.json();
    if (!reply.ok || String(result.success) !== "true") throw new Error(result.message);
    form.reset();
    sent.textContent = "Your request was sent. We’ll get back to you soon.";
  } catch {
    sent.textContent = `Your request didn’t go through. Please call ${PHONE}.`;
  }
  button.disabled = false;
  button.textContent = "Send request";
});
