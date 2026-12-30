"""Chat em Streamlit sobre Selic, IPCA e câmbio."""

import sys
import uuid
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent.service import AgentService
from exceptions import AgentError
from main import bootstrap
from schemas.results import AgentAnswer


@st.cache_resource
def load_service() -> AgentService:
    """Cria o agente uma vez por processo (a memória é separada por sessão)."""
    return AgentService(bootstrap())


def render_answer(answer: AgentAnswer) -> None:
    """Mostra a resposta, as fontes e os detalhes da execução."""
    st.markdown(answer.answer)
    for source in answer.sources:
        code = f" (SGS {source.series_code})" if source.series_code else ""
        st.caption(
            f"Fonte: {source.source}, {source.series}{code}, "
            f"{source.period_start} a {source.period_end}"
        )
    with st.expander("Detalhes da execução"):
        st.json(answer.model_dump(include={"tool_calls", "usage", "prompt_id", "refusal_reason"}))


st.set_page_config(page_title="Agente Economista BCB", page_icon="📈")
st.title("📈 Agente Economista BCB")
st.caption("Selic, IPCA e câmbio com dados do Banco Central. Não é recomendação de investimento.")

st.session_state.setdefault("session_id", str(uuid.uuid4()))
st.session_state.setdefault("messages", [])

for role, content in st.session_state["messages"]:
    with st.chat_message(role):
        if role == "assistant":
            render_answer(content)
        else:
            st.markdown(content)

if question := st.chat_input("Ex.: qual o IPCA acumulado em 12 meses?"):
    st.session_state["messages"].append(("user", question))
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Consultando o BCB..."):
                answer = load_service().ask(question, st.session_state["session_id"])
        except AgentError as exc:
            st.error(str(exc))
        else:
            render_answer(answer)
            st.session_state["messages"].append(("assistant", answer))
