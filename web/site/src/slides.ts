/** Moves between the sections of the front page with the arrow keys, the pager or the wheel. */

const main = document.querySelector("main") as HTMLElement;
const sections = [...main.querySelectorAll("section")];
const dots = [...document.querySelectorAll(".pager a")];
const arrows = [...document.querySelectorAll<HTMLButtonElement>(".pager button")];
let current = 0;

function show(index: number) {
  current = index;
  dots.forEach((dot, position) => {
    dot.toggleAttribute("aria-current", position === index);
  });
  for (const arrow of arrows) arrow.disabled = !sections[index + Number(arrow.dataset.step)];
}

function move(step: number) {
  const section = sections[current + step];
  if (!section) return;
  show(current + step);
  section.scrollIntoView();
}

const observer = new IntersectionObserver(
  (entries) => {
    const entry = entries.find(({ isIntersecting }) => isIntersecting);
    if (entry) show(sections.indexOf(entry.target as HTMLElement));
  },
  { root: main, threshold: 0.6 },
);
for (const section of sections) observer.observe(section);

for (const arrow of arrows) {
  arrow.addEventListener("click", () => move(Number(arrow.dataset.step)));
}

document.addEventListener("keydown", (event) => {
  const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
  // With a modifier, the arrow keys belong to the browser. In a tab, they choose another one.
  if (!step || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (event.target instanceof HTMLInputElement) return;
  event.preventDefault();
  move(step);
});

let turned = 0;
main.addEventListener(
  "wheel",
  ({ deltaX, deltaY, timeStamp }) => {
    const { scrollHeight, clientHeight } = sections[current] as HTMLElement;
    if (Math.abs(deltaX) >= Math.abs(deltaY) || scrollHeight > clientHeight) return;
    // A single gesture sends many events.
    if (timeStamp - turned > 200) move(Math.sign(deltaY));
    turned = timeStamp;
  },
  { passive: true },
);
