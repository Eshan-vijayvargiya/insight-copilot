// Where the API lives. Add ?api=http://127.0.0.1:8000 to the page URL to test against a local server.
window.COPILOT_API = new URLSearchParams(location.search).get("api") || "https://insight-copilot-api.onrender.com";
