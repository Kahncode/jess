// The device's one database, "jess" in IndexedDB: opened for each use and closed after it, by the app and by its
// service worker, so neither ever holds the other back from a new version.

const NAME = "jess";
const VERSION = 2;

export const SAVED = "saved";
export const ANSWERS = "answers";
/** What you added and Jess hasn't yet, by id. */
export const CAPTURES = "captures";
/** Recordings, in the pieces they came in, and files, in one: [capture id, number]. */
export const PIECES = "pieces";

const STORES: [string, IDBObjectStoreParameters?][] = [
  [SAVED],
  [ANSWERS, { keyPath: "key" }],
  [CAPTURES, { keyPath: "id" }],
  [PIECES],
];

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(NAME, VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      for (const [name, options] of STORES)
        if (!db.objectStoreNames.contains(name)) db.createObjectStore(name, options);
    };
    request.onsuccess = () => {
      resolve(request.result);
    };
    request.onerror = () => {
      reject(request.error ?? new Error("IndexedDB didn't open"));
    };
  });
}

/** One transaction: `work` makes its requests; resolves with the last one's result once it is written. */
export async function run<T>(
  stores: string[],
  mode: IDBTransactionMode,
  work: (transaction: IDBTransaction) => IDBRequest<T> | undefined,
): Promise<T | undefined> {
  const db = await open();
  try {
    return await new Promise<T | undefined>((resolve, reject) => {
      const transaction = db.transaction(stores, mode);
      const request = work(transaction);
      transaction.oncomplete = () => {
        resolve(request?.result);
      };
      transaction.onerror = transaction.onabort = () => {
        reject(transaction.error ?? new Error("IndexedDB refused the change"));
      };
    });
  } finally {
    db.close();
  }
}
