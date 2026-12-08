# Personal Render build

This private spinoff adds a hosted, phone-accessible path for downloading and editing Brandon’s own GTA VI Xbox cloud save. It is experimental and is not an official Save Garage release.

## Deploying on Render

The repository includes `render.yaml` for one Free Python web service. In Render, connect the private GitHub repository, create a Blueprint from it, and provide `SAVEGARAGE_PASSWORD` when prompted. Use a unique password with at least 24 characters. The app uses the `savegarage` Basic-auth username, HTTPS at the Render edge, the Render-assigned hostname, and `/healthz` as its health check. Do not put the password in GitHub or in this file.

This configuration requests one Free instance and no persistent disk. Render’s Free web services currently provide 0.1 CPU and 512 MB RAM. They may spin down after 15 minutes without traffic, and files on the instance can be lost on spin-down, restart, or deploy. A Free service cannot attach a persistent disk. [1] [2]

## Using it from a phone

Open the Render URL in a browser and enter the Basic-auth username and password. Choose the hosted Xbox sign-in option. The page displays a Microsoft device code; open `https://www.microsoft.com/link` separately, sign in to the Microsoft account that owns the GTA VI save, and enter the code. Back in Save Garage, select the GTA VI title, connect, and download the cloud save.

Before editing, use **Download original cloud backup to this device** and keep that ZIP somewhere outside Render. The export contains the integrity-verified original cloud backup, not the edited workspace. The UI requires explicit confirmation before a cloud upload and retains the existing pre-write backup, preflight, ETag, and read-back checks.

## Data handling and limits

Microsoft and Xbox do not offer this device-code-to-Connected-Storage flow as a supported third-party save API. The hosted code uses unofficial service endpoints, so Microsoft can change or block it. The integration has not been tested with a live Microsoft login or a real cloud save. Keep an independent copy before attempting any send-back; this project cannot guarantee account outcomes.

The XSTS credential and proof key stay in process memory. Temporary account state, downloaded cloud backups, and edit workspaces go under `/tmp`; startup cleanup removes old state, and sign-out clears the temporary account and save data. Render’s Free filesystem is temporary, so do not use the service as the only copy of a save. A wake-up after idle, restart, or redeploy can require a fresh sign-in and cloud download. [1] [3]

The hosted app is protected by HTTP Basic authentication, exact-host and HTTPS checks, and same-origin write checks. Keep the URL and password private. Rotate the password through the Render service’s environment settings if it is exposed.

## References

[1]: https://render.com/docs/free "Render free web services"
[2]: https://render.com/docs/blueprint-spec "Render Blueprint specification"
[3]: https://render.com/docs/environment-variables "Render environment variables"
