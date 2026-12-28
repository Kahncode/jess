// The icons, and the one icon of each action (docs/design/DESIGN.md, Components). A button is told its action; it never
// guesses it from its label. One icon per action, and one action per icon.

/** Every symbol of `icons.svg`. */
export const ICON_NAMES = [
  "mic",
  "send",
  "undo",
  "plus",
  "play",
  "lock",
  "warn",
  "trash",
  "pause",
  "sun",
  "inbox",
  "cal",
  "folder",
  "menu",
  "chat",
  "search",
  "clock",
  "pin",
  "mail",
  "link",
  "file",
  "check",
  "close",
  "right",
  "left",
  "down",
  "filter",
  "book",
  "list",
  "graph",
  "key",
  "repeat",
  "edit",
  "bell",
  "user",
  "sliders",
  "plug",
  "history",
  "more",
  "plane",
  "skip",
  "run",
  "speaker",
  "external",
  "eye",
  "download",
  "install",
  "exit",
  "copy",
  "tack",
] as const;

export type IconName = (typeof ICON_NAMES)[number];

/**
 * What a button does, and its icon. The labels in the comments are examples of each meaning: the label is written for
 * its screen, the action says what it means.
 */
export const ACTION_ICONS = {
  close: "close", // Don't, Leave it, Dismiss, Discard, Close, No, Stop, Clear, Don't go back
  delete: "trash", // Delete, Remove, Drop
  undo: "undo", // Undo, Back to, Go back to this time
  send: "plane", // Send it
  later: "clock", // Wait, Later, Not now
  remind: "bell", // Remind me, Allow notifications
  repeat: "repeat", // Ask me again, Keep telling me
  skip: "skip",
  pause: "pause",
  run: "run", // Resume, Start, Run, Try it now, Test and save the bucket
  edit: "edit", // Change, Edit, Review, Write
  connect: "plug", // Connect, Reconnect, Sign in, Set up, Replace, Enter the key
  passkey: "key", // Create a passkey, Confirm with your passkey
  plan: "cal", // Move, Plan, Put it in
  "open-elsewhere": "external", // Open in Google Calendar
  show: "eye", // Open, See, Show, Preview
  download: "download",
  install: "install",
  add: "plus", // Add, New
  record: "mic",
  talk: "chat", // Talk, Ask
  listen: "speaker", // Listen: reads it aloud
  forward: "right", // Give it to, Prepare, Continue
  self: "user", // I'll do it
  less: "down", // Less of this
  sort: "list",
  "choose-file": "file",
  confirm: "check", // Done, Keep, Use, Yes, Confirm, Allow, Save
  history: "history", // What changed, and when
  "sign-out": "exit", // Sign out
  copy: "copy", // The corner of a code field
  unpin: "tack", // Unpin
} as const satisfies Record<string, IconName>;

export type Action = keyof typeof ACTION_ICONS;
