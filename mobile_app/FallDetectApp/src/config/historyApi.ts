/** Deployment settings for the current EC2 API.
 * Supply a short-lived token from the application's real login/session layer;
 * never put an AWS access key or Firebase service-account key in this file.
 */
export interface HistoryApiConfig {
  baseUrl: string;
  deviceId: string;
  getAccessToken: () => Promise<string | null>;
  format?: 'cursor' | 'snapshot';
  allowInsecureHttp?: boolean;
}

export const historyApiConfig: HistoryApiConfig = {
  format: 'snapshot',
  // Temporary compatibility with the existing EC2 deployment; use HTTPS later.
  allowInsecureHttp: true,
  // Trỏ đến IP và Port của máy chủ FastAPI trên AWS EC2
  baseUrl: 'http://15.134.228.181:5000',
  
  // Trùng khớp với device_id của hệ thống Raspberry Pi
  deviceId: 'pi-01',
  
  // Trả về token API để xác thực (Khớp với API_SECRET_KEY đã cài trên EC2)
  getAccessToken: async () => 'appFallDetect',
};

export const usesServerHistory = () => historyApiConfig.format === 'snapshot' &&
  !!historyApiConfig.baseUrl && !!historyApiConfig.deviceId;
