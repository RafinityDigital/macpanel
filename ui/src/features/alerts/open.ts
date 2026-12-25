/** Another part of the page asks the bell in the header to open. */
export const OPEN_ALERTS = "panel-open-alerts";
export const openAlerts = () => void window.dispatchEvent(new Event(OPEN_ALERTS));
