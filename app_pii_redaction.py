"""Run: python -m streamlit run app_pii_redaction.py"""

from azure.core.exceptions import AzureError, ClientAuthenticationError, HttpResponseError
import streamlit as st

from pii_redaction import MAX_TICKET_LENGTH, SAMPLE_TICKET, language_endpoint, redact_ticket


def main() -> None:
    st.set_page_config(page_title="Protect sensitive information", layout="wide")
    st.title("Protect sensitive information")
    st.subheader("Redact personal information before sharing support tickets")
    st.caption("Support ticket -> Azure Language PII detection -> Redacted ticket for review")

    with st.sidebar:
        st.header("Demo setup")
        st.write("Azure Language: personally identifiable information (PII) detection")
        st.write("Uses the existing Foundry resource. No generative model is involved.")
        try:
            st.code(language_endpoint(), language=None)
        except ValueError as error:
            st.error(str(error))
        st.caption("Local authentication: az login")
        st.caption("Language: English. All detected PII is masked, regardless of confidence.")
        st.info("The sample is fictional. Use synthetic data for this demo.")

    st.warning(
        "PII detection can miss information. Review the redacted ticket before sharing. "
        "No external ticket-sharing system is connected."
    )
    original, redacted = st.columns(2)
    with original:
        st.markdown("### 1. Original ticket")
        ticket = st.text_area(
            "Support ticket (English)",
            value=SAMPLE_TICKET,
            height=300,
            max_chars=MAX_TICKET_LENGTH,
            key="pii_ticket",
        )
        submitted = st.button("Detect PII and redact", type="primary")
    with redacted:
        st.markdown("### 2. Redacted ticket")
        if not submitted:
            st.info("Select 'Detect PII and redact' to generate a redacted copy.")
        else:
            try:
                with st.spinner("Detecting and redacting personal information..."):
                    result = redact_ticket(ticket)
            except ValueError as error:
                st.error(str(error))
            except ClientAuthenticationError:
                st.error("Azure sign-in failed. Run az login, then try again. Sharing is blocked.")
            except HttpResponseError as error:
                st.error(
                    f"Azure Language request failed (HTTP {error.status_code}). "
                    "Check Language availability and your resource permissions. Sharing is blocked."
                )
            except AzureError:
                st.error(
                    "Unable to reach Azure Language. Check your connection and Azure sign-in. "
                    "Sharing is blocked."
                )
            except RuntimeError as error:
                st.error(str(error))
            else:
                st.code(result.redacted_text, language=None, wrap_lines=True)
                st.metric("PII entities masked", len(result.findings))
                if result.findings:
                    st.dataframe(
                        [
                            {"Category": item.category, "Confidence": f"{item.confidence:.0%}"}
                            for item in result.findings
                        ],
                        hide_index=True,
                        use_container_width=True,
                    )
                else:
                    st.info("No PII was detected. This does not guarantee the ticket is PII-free.")
                st.download_button(
                    "Download redacted ticket for review",
                    data=result.redacted_text,
                    file_name="redacted-support-ticket.txt",
                    mime="text/plain",
                    on_click="ignore",
                )
    st.caption(
        "The original text is sent to your Azure resource for analysis. "
        "This demo does not save tickets to disk or log their contents, and requests "
        "Azure Language service logging to be disabled. Editing the input clears the output."
    )


if __name__ == "__main__":
    main()
