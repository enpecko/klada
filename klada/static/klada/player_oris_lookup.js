document.addEventListener("DOMContentLoaded", () => {
  const registrationInput = document.getElementById("id_registration_number");
  if (!registrationInput || !window.kladaOrisLookupUrl) return;

  const button = document.createElement("button");
  button.type = "button";
  button.className = "button";
  button.textContent = "Načíst z ORISu";
  button.style.marginLeft = "0.5rem";
  registrationInput.insertAdjacentElement("afterend", button);

  const message = document.createElement("span");
  message.setAttribute("role", "status");
  message.style.marginLeft = "0.75rem";
  button.insertAdjacentElement("afterend", message);

  button.addEventListener("click", async () => {
    const registrationNumber = registrationInput.value.trim();
    if (!registrationNumber) {
      message.textContent = "Nejdřív zadej registrační číslo.";
      return;
    }

    const csrfInput = document.querySelector('[name="csrfmiddlewaretoken"]');
    button.disabled = true;
    message.textContent = "Načítám údaje z ORISu…";

    try {
      const response = await fetch(window.kladaOrisLookupUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
          "X-CSRFToken": csrfInput ? csrfInput.value : "",
        },
        body: new URLSearchParams({ registration_number: registrationNumber }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Načtení se nezdařilo.");

      document.getElementById("id_oris_id").value = data.oris_id;
      document.getElementById("id_first_name").value = data.first_name;
      document.getElementById("id_last_name").value = data.last_name;
      message.textContent = "Údaje načteny. Zkontroluj je a ulož hráče.";
    } catch (error) {
      message.textContent = error.message || "Načtení se nezdařilo.";
    } finally {
      button.disabled = false;
    }
  });
});
