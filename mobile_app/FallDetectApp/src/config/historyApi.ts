/** Non-secret deployment settings. Keep disabled until the EC2 API exists.
 * Supply a short-lived token from the application's real login/session layer;
 * never put an AWS access key or Firebase service-account key in this file.
 */
export interface HistoryApiConfig {
  baseUrl: string;
  deviceId: string;
  getAccessToken: () => Promise<string | null>;
}
export const historyApiConfig: HistoryApiConfig = {
  baseUrl: '',
  deviceId: '',
  getAccessToken: async () => null,
};
