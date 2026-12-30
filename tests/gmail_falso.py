"""Um Gmail de mentira para os testes: guarda mensagens na memória e responde como a API."""
import base64
import email
import email.policy
import json
import re
import time
from urllib.parse import parse_qs, urlparse


def _b(x: bytes) -> str:
    return base64.urlsafe_b64encode(x).decode().rstrip("=")


class GmailFalso:
    def __init__(self):
        self.msgs, self.rasc, self.enviados, self.chamadas, self.n = {}, {}, [], [], 0

    def por(self, bruto: bytes, etiquetas, conversa=""):
        self.n += 1
        mid = f"msg{self.n:05d}"
        self.msgs[mid] = {"id": mid, "threadId": conversa or f"thr{self.n:05d}", "labelIds": list(etiquetas), "bruto": bruto, "q": int(time.time() * 1000) + self.n}
        return self.msgs[mid]

    def _parte(self, p, pid, m):
        d = {"partId": pid, "mimeType": p.get_content_type(), "filename": p.get_filename() or "", "headers": [{"name": k, "value": str(v)} for k, v in p.items()], "body": {"size": 0}}
        if p.is_multipart():
            d["parts"] = [self._parte(f, f"{pid}.{i}".strip("."), m) for i, f in enumerate(p.iter_parts())]
        else:
            dados = p.get_payload(decode=True) or b""
            d["body"] = {"size": len(dados), **({"attachmentId": f"{m['id']}-{pid}"} if d["filename"] else {"data": _b(dados)})}
        return d

    def _ver(self, m):
        p = email.message_from_bytes(m["bruto"], policy=email.policy.default)
        corpo = p.get_body(("plain", "html"))
        return {"id": m["id"], "threadId": m["threadId"], "labelIds": m["labelIds"], "internalDate": str(m["q"]),
                "snippet": " ".join((corpo.get_content() if corpo else "").split())[:120], "payload": self._parte(p, "", m)}

    def http(self, metodo, url, dados=None, cab=None, timeout=0):
        u, q = urlparse(url), {k: v[-1] for k, v in parse_qs(urlparse(url).query).items()}
        self.chamadas.append((metodo, u.path, q))
        if "oauth2" in u.netloc:
            return {} if u.path == "/revoke" else {"access_token": "t", "refresh_token": "r", "expires_in": 3600, "scope": "https://www.googleapis.com/auth/gmail.modify"}
        c = u.path.split("/users/me/")[1]
        if c == "profile":
            return {"emailAddress": "dono@haizen.com"}
        if c == "settings/sendAs":
            return {"sendAs": [{"isDefault": True, "sendAsEmail": "dono@haizen.com", "displayName": "Dono Teste", "signature": "<b>Dono</b><br>HAIZEN"}]}
        if c == "labels":
            return {"labels": [{"id": "Label_1", "name": "Clientes", "type": "user"}, {"id": "INBOX", "name": "INBOX", "type": "system"}]}
        if c == "labels/INBOX":
            return {"threadsUnread": len({m["threadId"] for m in self.msgs.values() if {"INBOX", "UNREAD"} <= set(m["labelIds"])})}
        if c == "drafts/send":
            m = self.msgs[self.rasc.pop(json.loads(dados)["id"])]       # sem o rascunho: KeyError, como o 404
            m["labelIds"] = ["SENT"]
            self.enviados.append(email.message_from_bytes(m["bruto"], policy=email.policy.default))
            return {"id": m["id"], "threadId": m["threadId"]}
        if c.startswith("drafts") and metodo in ("POST", "PUT"):
            meta, resto = re.search(rb"\r\n\r\n(\{.*?\})\r\n--", dados, re.S)[1], dados.split(b"message/rfc822\r\n\r\n", 1)[1]
            m = self.por(resto.rsplit(b"\r\n--", 1)[0], ["DRAFT"], json.loads(meta)["message"].get("threadId", ""))
            rid = c.split("/")[1] if "/" in c else f"rasc{self.n:05d}"
            if rid in self.rasc:
                self.msgs.pop(self.rasc[rid])
            self.rasc[rid] = m["id"]
            return {"id": rid, "message": {"id": m["id"], "threadId": m["threadId"]}}
        if c == "drafts":
            return {"drafts": [{"id": k, "message": {"id": v, "threadId": self.msgs[v]["threadId"]}} for k, v in self.rasc.items()]}
        if c.startswith("drafts/"):
            rid = c.split("/")[1]
            if metodo == "DELETE":
                self.msgs.pop(self.rasc.pop(rid))
                return {}
            return {"id": rid, "message": self._ver(self.msgs[self.rasc[rid]])}
        if c == "threads":
            falta = {"in:inbox": "INBOX", "in:sent": "SENT", "in:trash": "TRASH", "is:unread": "UNREAD", "is:starred": "STARRED"}
            quer = {v for k, v in falta.items() if k in q.get("q", "")}
            ids = [m["threadId"] for m in sorted(self.msgs.values(), key=lambda m: -m["q"]) if quer <= set(m["labelIds"]) and ("TRASH" in quer or "TRASH" not in m["labelIds"])]
            return {"threads": [{"id": i} for i in dict.fromkeys(ids)]}
        if m := re.fullmatch(r"threads/(\w+)(?:/(\w+))?", c):
            ms = [x for x in self.msgs.values() if x["threadId"] == m[1]]
            if not ms:
                raise KeyError("esse e-mail não existe mais")
            corpo = json.loads(dados or b"{}")
            mais, menos = {"trash": (["TRASH"], ["INBOX"]), "untrash": (["INBOX"], ["TRASH"])}.get(m[2], (corpo.get("addLabelIds", []), corpo.get("removeLabelIds", [])))
            for x in ms:
                x["labelIds"] = [y for y in dict.fromkeys([*x["labelIds"], *mais]) if y not in menos]
            return {"id": m[1], "messages": [self._ver(x) for x in ms]}
        if m := re.fullmatch(r"messages/(\w+)/attachments/(\w+)-([\d.]+)", c):
            alvo = [self._ver(self.msgs[m[1]])["payload"]]
            p = email.message_from_bytes(self.msgs[m[1]]["bruto"], policy=email.policy.default)
            for i in m[3].split("."):
                p = list(p.iter_parts())[int(i)]
            return {"data": _b(p.get_payload(decode=True)), "n": len(alvo)}
        if m := re.fullmatch(r"messages/(\w+)", c):
            return self._ver(self.msgs[m[1]])
        raise AssertionError(f"rota não simulada: {metodo} {c}")


def exemplo(g: GmailFalso):
    from email.message import EmailMessage
    m = EmailMessage()
    m["From"], m["To"], m["Cc"] = "Maria Souza <maria@lojasol.com>", "dono@haizen.com", "Rui <rui@lojasol.com>"
    m["Subject"], m["Message-ID"], m["Date"] = "Proposta da identidade visual", "<a1@lojasol.com>", "Tue, 29 Dec 2026 10:00:00 -0300"
    m.set_content("Oi! Recebemos a proposta.\nDá para começar dia 10?\n\nMaria")
    m.add_alternative("<script>parent.HACK=1</script><p>Oi! Recebemos a proposta.</p><p><b>Dá para começar dia 10?</b></p><img src='https://rastreio.example/p.gif'><img src='cid:logo1'><p>Maria</p>", subtype="html")
    m.get_payload()[1].add_related(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="), "image", "png", cid="<logo1>", filename="logo.png")
    m.add_attachment(b"%PDF-1.4 x", maintype="application", subtype="pdf", filename="Briefing São João.pdf")
    um = g.por(m.as_bytes(), ["INBOX", "UNREAD"])
    m2 = EmailMessage()
    m2["From"], m2["To"], m2["Subject"] = "Google <no-reply@google.com>", "dono@haizen.com", "Relatório semanal"
    m2.set_content("Seu relatório está pronto.")
    g.por(m2.as_bytes(), ["INBOX"])
    return um
