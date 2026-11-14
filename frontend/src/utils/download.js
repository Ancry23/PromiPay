import api from "../api/axios";

// Authenticated download: the file comes through the API (with the token), then is handed to the browser.
export async function downloadFile(url, filename, params) {
  const response = await api.get(url, { params, responseType: "blob" });
  const objectUrl = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(objectUrl);
}
