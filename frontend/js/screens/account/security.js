import * as audit from "./audit.js";
import * as password from "./password.js";
import * as sessions from "./sessions.js";
import * as totp from "./totp.js";

export function render() {
  return [password, totp, sessions, audit].map((section) => section.render());
}
