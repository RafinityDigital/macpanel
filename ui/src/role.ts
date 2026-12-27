/** Role of the account that is signed in: "admin", "operator" or "viewer". Its own module, so that shared components can read it without the network layer. */
let role = "admin";
export const setRole = (r: string) => {
  role = r || "admin";
};
export const getRole = () => role;

/** Pages for an operator, who manages the sites and databases an admin picked. The server refuses everything else (internal/core/operator.go). */
const OPERATOR_PAGES = ["website", "database", "keamanan", "dokumen", "profil"];
export const mayOpen = (page: string, r: string = role): boolean => (r === "operator" ? OPERATOR_PAGES.includes(page) : page !== "pengguna" || r === "admin");
export const isOperator = () => role === "operator";
export const homePage = () => (isOperator() ? "website" : "ringkasan");
