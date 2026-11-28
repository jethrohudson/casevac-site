/* Launch notify forms: open a prefilled mailto to support@casevac.app.
   This site does not collect or store email addresses. */
(function () {
  function isEmail(value) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);
  }

  document.querySelectorAll("form.notify-form").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var input = form.querySelector('input[type="email"]');
      var email = ((input && input.value) || "").trim();
      if (!email || !isEmail(email)) {
        return;
      }
      event.preventDefault();
      var body =
        "Please notify me when CASEVAC is available on the App Store.\n\nEmail: " +
        email +
        "\n";
      var url =
        "mailto:support@casevac.app?subject=" +
        encodeURIComponent("Notify me at launch") +
        "&body=" +
        encodeURIComponent(body);
      window.location.href = url;
    });
  });
})();
