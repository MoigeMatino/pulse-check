// The profile menu (#180): the avatar opens it. Who is signed in, access
// tokens, alert settings, change password, sign out. It follows the ARIA menu
// button pattern: Enter, Space or Down opens it on the first item, Up on the
// last; arrow keys, Home and End move; Escape, Tab, a click outside or
// choosing an item closes it.

const $ = (id) => document.getElementById(id);

export function setupProfileMenu({ changePassword }) {
  const button = $("profile-button");
  const menu = $("profile-menu");
  const items = () => [...menu.querySelectorAll("[role=menuitem]")];

  const open = (focus = 0) => {
    menu.hidden = false;
    button.setAttribute("aria-expanded", "true");
    $("menu-note").textContent = "";
    const list = items();
    list.at(focus)?.focus();
  };
  const close = ({ refocus = true } = {}) => {
    if (menu.hidden) return;
    menu.hidden = true;
    button.setAttribute("aria-expanded", "false");
    if (refocus) button.focus();
  };

  button.addEventListener("click", () => (menu.hidden ? open() : close()));
  button.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown") { event.preventDefault(); open(0); }
    if (event.key === "ArrowUp") { event.preventDefault(); open(-1); }
  });
  menu.addEventListener("keydown", (event) => {
    const list = items();
    const at = list.indexOf(document.activeElement);
    const to = { ArrowDown: (at + 1) % list.length, ArrowUp: (at - 1 + list.length) % list.length, Home: 0, End: list.length - 1 }[event.key];
    if (to != null) {
      event.preventDefault();
      list[to].focus();
    } else if (event.key === "Escape") {
      event.preventDefault();
      close();
    } else if (event.key === "Tab") {
      close({ refocus: false });
    }
  });
  // Links close it as they go; the two buttons do their own thing.
  menu.addEventListener("click", (event) => {
    if (event.target.closest("a[role=menuitem]")) close({ refocus: false });
  });
  document.addEventListener("pointerdown", (event) => {
    if (!menu.hidden && !menu.contains(event.target) && !button.contains(event.target)) close({ refocus: false });
  });

  $("change-password").addEventListener("click", async () => {
    $("menu-note").textContent = "Sending…";
    try {
      $("menu-note").textContent = await changePassword();
    } catch (error) {
      $("menu-note").textContent = error.message;
    }
  });
}
