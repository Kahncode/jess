/** Leave the app for another site in this window, such as Google's sign-in, which comes back by itself. */
export function leaveFor(address: string): void {
  location.assign(address);
}
