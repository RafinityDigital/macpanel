// What the forms share: what a field still needs, and why the main button is disabled. {what} is a list of field names inside the sentence.
const form: Record<string, string> = {
  "form.required": "Required.",
  "form.lacks": "Still needed: {what}.",
  "form.valid": "a valid {what}",
  "form.ready": "Everything is filled in.",
  "form.clean": "No changes yet.",
  "form.unsaved": "Some changes are not saved.",
  "form.range": "Enter a number from {lo} to {hi}.",
  "confirm.differs": "Not the same as {word} yet.",
  "confirm.lack": "type {word} again",
  "form.above": "This cannot run yet. The reason is above.",
  "form.ack": "your approval",
};

export default form;
