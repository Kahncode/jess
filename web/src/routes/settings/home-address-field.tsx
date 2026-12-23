// The home address, on one line, in the onboarding and in Settings, You.

import { Field } from "@/components/field";

/**
 * Asks browsers and password managers to leave the field alone. No `autocomplete` value means a whole address on one
 * line: `street-address` leaves out the city. Password managers may ignore `off`, so each has its own attribute:
 * LastPass, 1Password, Bitwarden and Dashlane.
 */
const NO_AUTOFILL = {
  autoComplete: "off",
  "data-lpignore": "true",
  "data-1p-ignore": "true",
  "data-bwignore": "true",
  "data-form-type": "other",
};

/** The home address, typed whole: autofill would give only its street. */
export function HomeAddressField({
  placeholder,
  value,
  onChange,
}: {
  placeholder?: string | undefined;
  value: string;
  onChange: (place: string) => void;
}) {
  return (
    <Field
      label="Home address"
      placeholder={placeholder}
      value={value}
      maxLength={500}
      {...NO_AUTOFILL}
      onChange={(event) => {
        onChange(event.target.value);
      }}
    />
  );
}
