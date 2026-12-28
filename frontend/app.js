const messages = document.getElementById("messages");
const form = document.getElementById("ask-form");
const input = document.getElementById("question");

function addMsg(text, who, sources) {
  const div = document.createElement("div");
  div.className = "msg " + who;
  text.split(/(https?:\/\/[^\s]+)/g).forEach((part) => {
    if (/^https?:\/\//.test(part)) {
      const a = document.createElement("a");
      a.href = part; a.textContent = part; a.target = "_blank"; a.rel = "noopener";
      div.appendChild(a);
    } else div.appendChild(document.createTextNode(part));
  });
  if (sources && sources.length) {
    const src = document.createElement("span");
    src.className = "src";
    src.textContent = "Sources: " + sources.join(" · ");
    div.appendChild(src);
  }
  messages.appendChild(div);
  messages.scrollTop = messages.scrollHeight;
  return div;
}

async function ask(question) {
  addMsg(question, "user");
  const pending = addMsg("Thinking…", "bot");
  try {
    const res = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await res.json();
    pending.remove();
    addMsg(data.answer, "bot", data.sources);
  } catch (e) {
    pending.remove();
    addMsg("Sorry, the assistant is unreachable right now. Try again in a bit.", "bot");
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const q = input.value.trim();
  if (!q) return;
  input.value = "";
  ask(q);
});

document.querySelectorAll(".chips button").forEach((btn) =>
  btn.addEventListener("click", () => ask(btn.dataset.q))
);

addMsg("Hi! I'm Atlas. Ask me about his experience, projects, hackathons, skills, or certificates.", "bot");
