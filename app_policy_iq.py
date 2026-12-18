"""Run: python -m streamlit run app_policy_iq.py

First run python policy_agent.py once to create the Foundry agent/connection.
The project identity needs Search Index Data Reader on the Search service.
"""

import streamlit as st

from policy_agent import AGENT_NAME, KNOWLEDGE_BASE, KNOWLEDGE_SOURCE, ask_policy


def main() -> None:
    st.set_page_config(page_title="Travel Policy - Foundry IQ", layout="wide")
    st.title("Travel Policy Assistant")
    st.caption("Question -> Foundry agent -> Foundry IQ policy retrieval -> Grounded answer")
    with st.sidebar:
        st.header("Only knowledge source")
        st.write(f"Knowledge base: `{KNOWLEDGE_BASE}`")
        st.write(f"Policy source: `{KNOWLEDGE_SOURCE}`")
        st.write(f"Agent: `{AGENT_NAME}`")
        st.info('No supporting policy information: "Not Found"')
        st.caption("No web search or general-knowledge tools. Each question retrieves fresh evidence.")
        st.caption("Try: What is the domestic hotel limit?")
        st.caption("Try: Does the company reimburse airport lounge access?")
        if st.button("Clear conversation"):
            st.session_state.pop("policy_messages", None)
            st.rerun()

    messages = st.session_state.setdefault("policy_messages", [])
    for message in messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message.get("trace"):
                with st.expander("Foundry IQ retrieval evidence"):
                    st.json(message["trace"])

    question = st.chat_input("Ask about the company travel policy")
    if question:
        messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.write(question)
        with st.chat_message("assistant"):
            try:
                with st.spinner("Retrieving the policy from Foundry IQ..."):
                    answer, trace = ask_policy(question)
            except Exception as error:
                st.error("Unable to retrieve or generate an answer. This is not a 'Not Found' result.")
                st.exception(error)
            else:
                st.markdown(answer)
                with st.expander("Foundry IQ retrieval evidence"):
                    st.json(trace)
                messages.append({"role": "assistant", "content": answer, "trace": trace})


if __name__ == "__main__":
    main()
