// What a part Jess has, or a script, is given: its fields, read from its JSON Schema, as they are typed and as the API
// takes them. A field no form can hold is left as it is, and named when the part can't do without it.

export type Settings = Record<string, unknown>;
export type Schema = Record<string, unknown>;
export type TypedSettings = Record<string, string | boolean>;

export interface Setting {
  name: string;
  label: string;
  hint: string | undefined;
  /** `list`: one on each line. */
  kind: "text" | "number" | "integer" | "boolean" | "choice" | "list";
  required: boolean;
  options: string[];
  least: number | undefined;
  most: number | undefined;
  initial: unknown;
}

export interface Fields {
  fields: Setting[];
  /** The names of those it needs that can't be typed here. */
  missing: string[];
}

// Jess gives it what the parts before it found (jess/commands/routines/found.py)
const GIVEN_BY_JESS = "found";

const isSchema = (value: unknown): value is Schema =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const text = (value: unknown) => (typeof value === "string" ? value : undefined);
const number = (value: unknown) => (typeof value === "number" ? value : undefined);

/** What it names in `$defs`, and what it is when it isn't left out. */
function resolved(schema: Schema, root: Schema): Schema {
  const name = text(schema.$ref)?.split("/").at(-1);
  if (name && isSchema(root.$defs) && isSchema(root.$defs[name]))
    return { ...root.$defs[name], ...schema, $ref: undefined };
  const others = (Array.isArray(schema.anyOf) ? schema.anyOf : [])
    .filter(isSchema)
    .filter((each) => each.type !== "null");
  const [one] = others;
  return one && others.length === 1
    ? { ...resolved(one, root), ...schema, anyOf: undefined }
    : schema;
}

function kindOf(schema: Schema, root: Schema): Setting["kind"] | null {
  if (Array.isArray(schema.enum))
    return schema.enum.every((each) => typeof each === "string") ? "choice" : null;
  if (schema.type === "array")
    return isSchema(schema.items) && kindOf(resolved(schema.items, root), root) === "text"
      ? "list"
      : null;
  if (schema.type === "string") return "text";
  return schema.type === "number" || schema.type === "integer" || schema.type === "boolean"
    ? schema.type
    : null;
}

const inWords = (name: string) => {
  const words = name.replaceAll("_", " ");
  return words.slice(0, 1).toUpperCase() + words.slice(1);
};

export function fieldsOf(schema: Schema | null | undefined): Fields {
  const found: Fields = { fields: [], missing: [] };
  if (!schema || !isSchema(schema.properties)) return found;
  const needed: unknown[] = Array.isArray(schema.required) ? schema.required : [];
  for (const [name, given] of Object.entries(schema.properties)) {
    if (name === GIVEN_BY_JESS || !isSchema(given)) continue;
    const each = resolved(given, schema);
    const kind = kindOf(each, schema);
    const required = needed.includes(name);
    // Pydantic titles a field with its name, each word with a capital
    const label = inWords(name);
    const title = text(given.title);
    if (kind === null) {
      if (required) found.missing.push(label);
      continue;
    }
    found.fields.push({
      name,
      label: title && title.toLowerCase() !== label.toLowerCase() ? title : label,
      hint: text(each.description),
      kind,
      required,
      options: kind === "choice" ? (each.enum as string[]) : [],
      least: number(each.minimum),
      most: number(each.maximum),
      initial: each.default,
    });
  }
  return found;
}

export function typedSettings(fields: readonly Setting[], settings: Settings): TypedSettings {
  return Object.fromEntries(
    fields.map(({ name, kind, initial }): [string, string | boolean] => {
      const value = settings[name] ?? initial;
      if (kind === "boolean") return [name, value === true];
      if (Array.isArray(value)) return [name, value.join("\n")];
      return [name, typeof value === "string" || typeof value === "number" ? String(value) : ""];
    }),
  );
}

/** `was`: what it has now, with what no field shows. */
export function settingsFrom(
  fields: readonly Setting[],
  typed: TypedSettings,
  was: Settings,
): Settings {
  const settings = { ...was };
  for (const { name, kind, required } of fields) {
    const value = typed[name] ?? "";
    if (typeof value === "boolean") settings[name] = value;
    else if (kind === "list")
      settings[name] = value
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
    else if (value.trim() === "" && !required) Reflect.deleteProperty(settings, name);
    else settings[name] = kind === "number" || kind === "integer" ? Number(value) : value;
  }
  return settings;
}
