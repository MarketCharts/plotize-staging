import createClient from "openapi-fetch";

import { apiBaseUrl } from "./config";
import type { paths } from "./schema";

export const apiClient = createClient<paths>({
  baseUrl: apiBaseUrl(),
});
