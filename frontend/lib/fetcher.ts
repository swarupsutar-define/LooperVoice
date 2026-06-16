export async function authFetcher(url: string) {
  if (typeof window === "undefined") throw new Error("SSR");
  const token = localStorage.getItem("dashboard_token");
  if (!token) {
    window.location.href = "/login";
    throw new Error("No token");
  }
  const resp = await fetch(url, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  if (resp.status === 401) {
    localStorage.removeItem("dashboard_token");
    document.cookie = "dashboard_token=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT";
    window.location.href = "/login";
    throw new Error("Unauthorized");
  }
  if (!resp.ok) throw new Error(`Error ${resp.status}`);
  return resp.json();
}
