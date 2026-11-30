// Pixel Booth Cebu, the workshop stand-in: two screens, no build, no keys.
const show = (id) => {
  for (const screen of document.querySelectorAll("main")) screen.hidden = screen.id !== id;
};

document.getElementById("home").addEventListener("click", () => show("start"));
document.getElementById("step-inside").addEventListener("click", () => show("photo"));
document.getElementById("sample").addEventListener("click", () => {
  document.getElementById("next").disabled = false;
});
