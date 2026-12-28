/** Put a value in a field of a guide's form, or with null, what it held at first. */
export function fillIn(form: HTMLFormElement, field: string, value: string | null) {
  const input = form.elements.namedItem(field);
  if (input instanceof HTMLInputElement) input.value = value ?? input.defaultValue;
}
