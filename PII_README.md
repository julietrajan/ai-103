# Protect sensitive information: support ticket demo

Redact personal information before a support ticket is shared with another team
or vendor. This standalone Streamlit demo uses **Azure Language PII detection**,
not an LLM, regex replacement, or a new Foundry agent.

## Setup and run

Use the Python environment that runs the other workspace demos:

```powershell
python -m pip install "azure-ai-textanalytics>=5.3,<6" azure-identity python-dotenv streamlit
az login
python -m streamlit run app_pii_redaction.py
```

The existing `.env` setting `FOUNDRY_PROJECT_ENDPOINT` is reused. For example,
`https://<resource>.services.ai.azure.com/api/projects/<project>` becomes
`https://<resource>.services.ai.azure.com` for the Language API. This is the
**same Foundry resource and hostname**, without the project-specific path.
There is no model deployment setting or API key to configure.

The Foundry resource must support Azure Language, and the signed-in user needs
Language data-plane access, for example **Cognitive Services User** on that
resource. A project-only role may not grant resource-level Language access.
If you receive HTTP 401/403, check `az login`, the selected tenant, resource
permissions, and network access. A 404 can indicate that the resource or endpoint
does not support the Language API. The demo never switches resources automatically.

## Present the demo

1. Start with the fictional ticket already in the editor.
2. Select **Detect PII and redact**.
3. Compare the original with Azure's masked text: names, contact details, and
   addresses can be removed while the login problem remains understandable.
4. Inspect the detected categories and confidence scores. The findings table
   intentionally omits original PII values.
5. Review the output, then download the redacted ticket. Only the redacted text
   goes into the download; no ticket is sent to an external sharing system.
6. Edit the ticket to remove the previous output, then redact again.

English text only in this demo, with a conservative 5,120-character limit.
All detected entities are redacted; there is no confidence cutoff that could
leave low-confidence PII visible. Failed analysis, service warnings, and missing
output block download rather than returning the original as a fallback.

PII detection is probabilistic: **review every output before sharing**. No
detection does not establish that a ticket is free of sensitive information.
Use synthetic tickets in this demo. The original is transmitted to your Azure
resource for analysis and remains in the browser/Streamlit session while open;
the application does not persist tickets or log their contents. API requests
set `disable_service_logs=True` and disable SDK HTTP logging. These settings are
not a blanket guarantee about all Azure diagnostic or infrastructure retention.
This is a local demonstration, not a production data-loss-prevention gateway.
For hosting, replace the local-only `AzureCliCredential` with managed identity.

## Offline validation

```powershell
python -m unittest test_pii_redaction
```

See the [Azure Language PII quickstart](https://learn.microsoft.com/azure/ai-services/language-service/personally-identifiable-information/quickstart?pivots=programming-language-python).
