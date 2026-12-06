// Keep a single proxy implementation; the old URL remains a compatibility alias.
export { GET, HEAD, POST, PUT, PATCH, DELETE } from "../../datareel/[...path]/route";
export const runtime = "nodejs";
