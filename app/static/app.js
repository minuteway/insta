const form = document.getElementById("search");
if (form) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const msg = document.getElementById("msg");
    const q = document.getElementById("q").value.trim();
    msg.hidden = true;
    try {
      const res = await fetch("/api/search?q=" + encodeURIComponent(q));
      const body = await res.json();
      if (res.ok) {
        window.location.href = body.url;
      } else {
        msg.textContent = body.message || "Unable to retrieve profile.";
        msg.hidden = false;
      }
    } catch (e) {
      msg.textContent = "Unable to retrieve profile.";
      msg.hidden = false;
    }
  });
}
