// Tests always use Indonesian, to be deterministic (jsdom reports en-US; the node environment has no localStorage).
import { setLang } from "./i18n";
setLang("id");
