const title = document.getElementById("status-title");
const body = document.getElementById("status-body");
const details = document.getElementById("details");

function setStatus(nextTitle, nextBody) {
  title.textContent = nextTitle;
  body.textContent = nextBody;
}

function showDetails(text) {
  details.hidden = false;
  details.textContent = text;
}

async function boot() {
  try {
    const invoke = window.__TAURI__?.core?.invoke;
    if (!invoke) {
      throw new Error("Tauri bridge is not available.");
    }

    setStatus(
      "Preparing secure local session",
      "Checking the Sub Rosa runtime and starting Streamlit."
    );

    const info = await invoke("start_backend");

    setStatus("Opening review workspace", `Connected at ${info.url}`);
    window.location.replace(info.url);
  } catch (error) {
    setStatus("Could not start Sub Rosa", "The desktop shell could not launch the local engine.");
    showDetails(
      [
        String(error),
        "",
        "Next checks:",
        "- Confirm install.sh completed successfully.",
        "- Confirm uv is installed and available at /opt/homebrew/bin/uv or ~/.local/bin/uv.",
        "- Send Dan the Streamlit log path if one is shown above."
      ].join("\n")
    );
  }
}

boot();
