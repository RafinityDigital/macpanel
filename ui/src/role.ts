/** Role of the account that is signed in: "admin" or "viewer". Its own module, so that shared components can read it without the network layer. */
let role = "admin";
export const setRole = (r: string) => {
  role = r || "admin";
};
export const getRole = () => role;
