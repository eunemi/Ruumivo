import { useMemo } from "react";
import { loadMobileAppConfig, type MobileAppConfig } from "../config/env";
import { MobileApiClient } from "../services/api-client";
import { MobileLogger } from "../utils/logger";

export interface MobileRuntime {
  readonly config: MobileAppConfig;
  readonly logger: MobileLogger;
  readonly apiClient: MobileApiClient;
}

export function useMobileConfig(): MobileRuntime {
  return useMemo(() => {
    const config = loadMobileAppConfig();
    const logger = new MobileLogger(config.isDevelopment);
    const apiClient = new MobileApiClient({
      baseUrl: config.apiBaseUrl,
      logger,
    });
    return { config, logger, apiClient };
  }, []);
}
