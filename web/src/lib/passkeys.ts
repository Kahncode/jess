// Passkeys with the browser's own API (`navigator.credentials`), against the API's routes of signing in (jess/api/access.py).
// The server sends its options as JSON, with binary values in base64url; the browser's answer goes back the same way.

import { errorCode, write } from "@/lib/api";

type Json = Record<string, unknown>;

export type SignInResult = "signed-in" | "no-passkey" | "refused" | "unreachable";
export type SetupResult = SignInResult | "code-refused" | "code-locked";

export interface Ceremony {
  challenge_id: string;
  options: Json;
}

export function fromBase64url(text: string): ArrayBuffer {
  const binary = atob(text.replaceAll("-", "+").replaceAll("_", "/"));
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes.buffer;
}

export function toBase64url(buffer: ArrayBuffer): string {
  let binary = "";
  for (const byte of new Uint8Array(buffer)) binary += String.fromCharCode(byte);
  return btoa(binary).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

interface Descriptor {
  id: string;
  type: "public-key";
  transports?: AuthenticatorTransport[];
}

const descriptors = (list: unknown) =>
  ((list ?? []) as Descriptor[]).map((d) => ({ ...d, id: fromBase64url(d.id) }));

export function creationOptions(json: Json): PublicKeyCredentialCreationOptions {
  const user = json.user as { id: string; name: string; displayName: string };
  return {
    ...(json as unknown as PublicKeyCredentialCreationOptions),
    challenge: fromBase64url(json.challenge as string),
    user: { ...user, id: fromBase64url(user.id) },
    excludeCredentials: descriptors(json.excludeCredentials),
  };
}

export function requestOptions(json: Json): PublicKeyCredentialRequestOptions {
  return {
    ...(json as unknown as PublicKeyCredentialRequestOptions),
    challenge: fromBase64url(json.challenge as string),
    allowCredentials: descriptors(json.allowCredentials),
  };
}

// A new passkey's answer; `getTransports` is missing from some browsers
interface Attestation {
  attestationObject: ArrayBuffer;
  getTransports?: () => string[];
}

function isAttestation(
  response: AuthenticatorResponse,
): response is AuthenticatorResponse & Attestation {
  return "attestationObject" in response;
}

/** The browser's answer as JSON: what `PublicKeyCredential.toJSON()` gives where it exists. */
export function credentialJson(credential: PublicKeyCredential): Json {
  const response = credential.response;
  const clientDataJSON = toBase64url(response.clientDataJSON);
  let answer: Json;
  if (isAttestation(response)) {
    answer = {
      clientDataJSON,
      attestationObject: toBase64url(response.attestationObject),
      transports: response.getTransports?.() ?? [],
    };
  } else {
    const assertion = response as AuthenticatorAssertionResponse;
    const handle = assertion.userHandle;
    answer = {
      clientDataJSON,
      authenticatorData: toBase64url(assertion.authenticatorData),
      signature: toBase64url(assertion.signature),
      userHandle: handle ? toBase64url(handle) : null,
    };
  }
  return {
    id: credential.id,
    rawId: toBase64url(credential.rawId),
    type: credential.type,
    response: answer,
    clientExtensionResults: credential.getClientExtensionResults(),
    authenticatorAttachment: credential.authenticatorAttachment,
  };
}

/** Options for a ceremony, or why there are none. `T`: the answer, a `Ceremony` or a write's around one. */
async function ceremony<T = Ceremony>(
  path: string,
  body?: unknown,
): Promise<T | "refused" | "unreachable"> {
  try {
    const response = await write(path, body);
    if (response.ok) return (await response.json()) as T;
    return response.status >= 500 ? "unreachable" : "refused";
  } catch {
    return "unreachable";
  }
}

/** Ask the device for a passkey: null when none was given, cancelled or timed out included. */
async function askDevice(
  ask: () => Promise<Credential | null>,
): Promise<PublicKeyCredential | null> {
  try {
    return (await ask()) as PublicKeyCredential | null;
  } catch {
    return null;
  }
}

/** Sign in with a passkey of this device, or of another one, such as a phone, by a QR code. */
export async function signInWithPasskey(otherDevice = false): Promise<SignInResult> {
  const started = await ceremony("/api/sign-in/options", { other_device: otherDevice });
  if (typeof started === "string") return started;
  const publicKey = requestOptions(started.options);
  const credential = await askDevice(() => navigator.credentials.get({ publicKey }));
  if (!credential) return "no-passkey";
  try {
    const answer = { challenge_id: started.challenge_id, credential: credentialJson(credential) };
    const response = await write("/api/sign-in", answer);
    if (response.ok) return "signed-in";
    return response.status >= 500 ? "unreachable" : "refused";
  } catch {
    return "unreachable";
  }
}

/** Your passkey's answer to a question the API passed on, as JSON: null when none was given. */
export async function passkeyAnswer(options: Json): Promise<Json | null> {
  const publicKey = requestOptions(options);
  const credential = await askDevice(() => navigator.credentials.get({ publicKey }));
  return credential && credentialJson(credential);
}

const SETUP_ERRORS: Record<string, SetupResult> = {
  setup_code_refused: "code-refused",
  setup_code_locked: "code-locked",
};

/** Create a passkey on this device with a setup code from the server, and sign in with it. */
export async function createPasskeyWithCode(code: string): Promise<SetupResult> {
  const started = await ceremony("/api/setup/options");
  if (typeof started === "string") return started;
  const publicKey = creationOptions(started.options);
  const credential = await askDevice(() => navigator.credentials.create({ publicKey }));
  if (!credential) return "no-passkey";
  try {
    const answer = {
      challenge_id: started.challenge_id,
      setup_code: code,
      credential: credentialJson(credential),
    };
    const response = await write("/api/setup", answer);
    if (response.ok) return "signed-in";
    if (response.status >= 500) return "unreachable";
    return SETUP_ERRORS[(await errorCode(response)) ?? ""] ?? "refused";
  } catch {
    return "unreachable";
  }
}

export type AddResult = "added" | "no-passkey" | "refused" | "unreachable";

/** Before adding a passkey, one you have answers: what the new one is then created with, or why there is nothing. */
export async function confirmAdding(): Promise<Ceremony | Exclude<AddResult, "added">> {
  const asked = await ceremony<{ value: Ceremony }>("/api/passkeys/confirm/options");
  if (typeof asked === "string") return asked;
  const { challenge_id, options } = asked.value;
  const credential = await passkeyAnswer(options);
  if (!credential) return "no-passkey";
  const allowed = await ceremony<{ value: Ceremony }>("/api/passkeys/options", {
    challenge_id,
    credential,
  });
  return typeof allowed === "string" ? allowed : allowed.value;
}

/** Create the new passkey, such as a phone's or a security key, once one you have confirmed it. */
export async function addPasskey({ challenge_id, options }: Ceremony): Promise<AddResult> {
  const publicKey = creationOptions(options);
  const credential = await askDevice(() => navigator.credentials.create({ publicKey }));
  if (!credential) return "no-passkey";
  try {
    const response = await write("/api/passkeys", {
      challenge_id,
      credential: credentialJson(credential),
    });
    if (response.ok) return "added";
    return response.status >= 500 ? "unreachable" : "refused";
  } catch {
    return "unreachable";
  }
}
