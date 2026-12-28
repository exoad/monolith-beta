"""Takes a message from the user."""
import threading


def send(text, agent=None):
    """Start a turn with this text, or queue it while the agent is busy."""
    agent = agent or m.s["agent"]
    with m.s["lock"]:
        if agent["busy"]:
            agent["queue"].append(text)
            m.touch()
            return
        agent.update(busy=True, stop=False)
    threading.Thread(target=m.turn, args=(agent, text), daemon=True).start()
