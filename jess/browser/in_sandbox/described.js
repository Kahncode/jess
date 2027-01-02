(each) => {
  const tag = each.tagName.toLowerCase(), type = (each.type || "").toLowerCase(), role = each.getAttribute("role");
  const kind = tag === "select" ? "choice" : type === "file" ? "file"
    : ["checkbox", "radio"].includes(type) ? type : ["submit", "button", "image", "reset"].includes(type) ? "button"
    : tag === "input" || tag === "textarea" || each.isContentEditable ? "text" : tag === "a" ? "link" : role || "button";
  const label = [...(each.labels || [])].map((one) => {
    const own = one.cloneNode(true);
    own.querySelectorAll("select, textarea").forEach((inner) => inner.remove());
    return own.textContent;
  }).join(" ");
  const said = each.getAttribute("aria-label") || label || each.placeholder || (kind === "button" && each.value)
    || each.innerText || each.title || each.alt || each.name || "";
  return {
    kind, name: said, needed: !!each.required, off: !!each.disabled,
    value: type === "password" ? "" : ["checkbox", "radio"].includes(type) ? String(each.checked)
      : tag === "select" ? [...each.selectedOptions].map((one) => one.label).join(", ") : kind === "text" ? each.value || "" : "",
    options: tag === "select" ? [...each.options].map((one) => one.label) : [],
  };
}
