import * as categories from "./categories.js";
import * as reminders from "./reminders.js";
import * as settings from "./settings.js";
import * as setup from "./setup.js";
import * as shortcuts from "./shortcuts.js";
import * as tags from "./tags.js";

export function render() {
  return [settings, shortcuts, categories, tags, reminders, setup].map((section) => section.render());
}
