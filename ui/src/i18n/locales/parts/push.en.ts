// Phone message sentences other than alert titles and details (alert.*). Only the server uses them: `make gen-api` copies them to internal/overview/notify_text_gen.go.
const push: Record<string, string> = {
  "push.recovered.t": "MacPanel recovered: {title}",
  "push.recovered.d": "This alert is no longer active.",
  "push.test.t": "MacPanel: test notification",
  "push.test.d": "If this message reached your phone, notifications are working.",
  "push.auto.failed.t": "MacPanel: automatic update failed",
  "push.auto.done.t": "MacPanel: {n} tools updated",
  "push.auto.done.t.one": "MacPanel: {n} tool updated",
  "push.auto.waiting.t": "MacPanel: updates available",
  "push.auto.failed": "Failed: {name}. The rest was not attempted; check the Updates page.",
  "push.auto.stopped": "Stopped before finishing; check the Updates page.",
  "push.auto.installed": "Installed: {names}.",
  "push.auto.more": "+{n} more",
  "push.auto.noBackup": "Nothing was installed because there is no recent successful backup.",
  "push.auto.waiting": "{n} updates are waiting for you.",
  "push.auto.waiting.one": "{n} update is waiting for you.",
};

export default push;
