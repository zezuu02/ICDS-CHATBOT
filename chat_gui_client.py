"""
ICS Chat — CustomTkinter GUI client.

Provides a Discord-inspired dark GUI with:
  - Login / Signup form
  - Slash-command autocomplete popup (type "/" to trigger)
  - Colour-coded chat display  (sentiment, URLs, errors, own/peer messages)
  - Sidebar with user info and quick command reference

Run:
    python chat_gui_client.py
    python chat_gui_client.py -d <server-ip>

Requires:
    pip install customtkinter
"""

import tkinter as tk
import customtkinter as ctk
import threading
import queue
import json
import time
import argparse
import socket as _socket
import urllib.request
import io

from chat_utils import mysend, myrecv, SERVER, CHAT_PORT, CHAT_WAIT, S_OFFLINE, S_LOGGEDIN
import client_state_machine as csm


# ── Theme ─────────────────────────────────────────────────────────────────────
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Discord-palette
C_BG       = "#36393f"
C_BG_DARK  = "#2f3136"
C_BG_INPUT = "#40444b"
C_FG       = "#dcddde"
C_MUTED    = "#72767d"
C_ACCENT   = "#7289da"
C_GREEN    = "#43b581"
C_ORANGE   = "#faa61a"
C_RED      = "#f04747"
C_WHITE    = "#ffffff"

# ── Slash commands shown in the autocomplete popup ────────────────────────────
SLASH_COMMANDS = [
    ("/time",           "Show current server time"),
    ("/who",            "List all connected users and groups"),
    ("/c <peer>",       "Connect to a peer and start chatting"),
    ("/? <term>",       "Search your personal chat history"),
    ("/p <N>",          "Retrieve Shakespeare sonnet N  (e.g. /p 18)"),
    ("/img <prompt>",   "Generate an AI image via DALL-E 3"),
    ("/keywords",       "Extract keywords from chat  (Groq GPT-OSS 120B)"),
    ("/ttt",            "Start Tic Tac Toe with current peer"),
    ("/botpersonality <style>", "Set Qilin AI personality"),
    ("/bye",            "Disconnect from current chat group"),
    ("/q",              "Quit the chat system"),
]


# ── Thin backend wrapper ──────────────────────────────────────────────────────

class GUIBackend:
    """
    Minimal socket + state-machine wrapper used by the GUI.
    Deliberately avoids the CLI-oriented Client / login() prompt loop.
    """

    def __init__(self, server_addr):
        self.server_addr = server_addr
        self.socket = None
        self.sm = None
        self.name = ""
        self.processing = False

    # --- connection & auth ---------------------------------------------------

    def connect(self):
        self.socket = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        self.socket.connect(self.server_addr)

    def close(self):
        try:
            self.socket.shutdown(_socket.SHUT_RDWR)
            self.socket.close()
        except Exception:
            pass

    def attempt_auth(self, action, username, password):
        """
        Send login/signup to the server.
        Returns (True, "") on success or (False, error_message).
        The socket must already be connected.
        """
        msg = json.dumps({"action": action, "name": username, "password": password})
        mysend(self.socket, msg)
        response = json.loads(myrecv(self.socket))
        status = response.get("status", "unknown")
        if status == "ok":
            self.name = username
            self.sm = csm.ClientSM(self.socket, server_ip=self.server_addr[0])
            self.sm.set_state(S_LOGGEDIN)
            self.sm.set_myname(username)
            return True, ""
        return False, _friendly_error(status)

    # --- chat loop -----------------------------------------------------------

    def run_chat_loop(self, output_queue, input_queue):
        """
        Runs in a daemon thread after successful login.
        Reads from input_queue (user commands) and peer socket,
        feeds both into ClientSM, pushes output to output_queue.
        """
        import select as _select
        out_msg = ""
        while self.sm.get_state() != S_OFFLINE:
            my_msg = ""
            peer_msg = ""

            # Drain one user command
            try:
                my_msg = input_queue.get_nowait()
            except queue.Empty:
                pass

            # Check socket for incoming peer data
            ready, _, _ = _select.select([self.socket], [], [], 0)
            if self.socket in ready:
                peer_msg = myrecv(self.socket)

            if my_msg or peer_msg:
                is_slow = bool(my_msg) and (
                    my_msg.lower().startswith('img ') or my_msg.lower() == 'keywords'
                )
                if is_slow:
                    self.processing = True
                    if my_msg.lower().startswith('img '):
                        output_queue.put(f'Generating image for "{my_msg[4:].strip()}"...\n')
                    else:
                        output_queue.put('Analyzing keywords in chat history...\n')

                out_msg = self.sm.proc(my_msg, peer_msg)
                if out_msg:
                    output_queue.put(out_msg)
                for event in self.sm.pop_game_events():
                    output_queue.put({"type": "ttt", "event": event})

                if is_slow:
                    self.processing = False

            time.sleep(CHAT_WAIT)

        try:
            self.close()
        except Exception:
            pass


def _friendly_error(status):
    mapping = {
        "username taken":  "That username is already taken — choose another.",
        "no-user":         "Username not found. Sign up first.",
        "wrong-password":  "Incorrect password.",
        "duplicate":       "Already logged in from another session.",
    }
    return mapping.get(status, f"Auth failed: {status}")


# ── Autocomplete popup ────────────────────────────────────────────────────────

class AutocompletePopup:
    """
    Toplevel Listbox positioned directly above the Entry widget.
    Arrow keys navigate, Tab/Return select, Escape hides.
    """

    ROW_H = 34

    def __init__(self, root, on_accept=None):
        self.root = root
        self.on_accept = on_accept
        self.popup: tk.Toplevel | None = None
        self.listbox: tk.Listbox | None = None
        self.current: list = []
        self.selected: int = -1

    # ── public ────────────────────────────────────────────────────────────────

    def update(self, entry_widget, filtered):
        self.current = filtered
        self.selected = -1
        if not filtered:
            self.hide()
            return
        self._ensure_popup()
        self.listbox.delete(0, "end")
        for cmd, desc in filtered:
            self.listbox.insert("end", f"  {cmd:<22}  {desc}")
        rows = min(len(filtered), 8)
        h = rows * self.ROW_H + 4
        w = max(entry_widget.winfo_width(), 660)
        x = entry_widget.winfo_rootx()
        y = entry_widget.winfo_rooty() - h - 2
        self.popup.geometry(f"{w}x{h}+{x}+{y}")
        self.popup.deiconify()
        self.popup.lift()

    def hide(self):
        if self.popup and self.popup.winfo_exists():
            self.popup.withdraw()
        self.selected = -1
        self.current = []

    def move(self, direction: int):
        if not self.current:
            return
        n = len(self.current)
        self.selected = (self.selected + direction) % n
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(self.selected)
        self.listbox.see(self.selected)

    def accept(self):
        """Return the chosen command string, or None."""
        idx = self.selected if self.selected >= 0 else (0 if self.current else -1)
        if 0 <= idx < len(self.current):
            return self.current[idx][0]
        return None

    def is_visible(self):
        return bool(
            self.popup and self.popup.winfo_exists()
            and self.popup.winfo_viewable()
        )

    # ── private ───────────────────────────────────────────────────────────────

    def _ensure_popup(self):
        if self.popup and self.popup.winfo_exists():
            return
        self.popup = tk.Toplevel(self.root)
        self.popup.wm_overrideredirect(True)
        self.popup.transient(self.root)
        self.popup.configure(bg="#18191c")
        self.listbox = tk.Listbox(
            self.popup,
            bg="#23272a", fg=C_FG,
            selectbackground=C_ACCENT, selectforeground=C_WHITE,
            font=("Consolas", 13),
            activestyle="none",
            borderwidth=0,
            highlightthickness=1,
            highlightcolor=C_ACCENT,
            relief="flat",
        )
        self.listbox.pack(fill="both", expand=True, padx=1, pady=1)
        self.listbox.bind("<ButtonRelease-1>", self._on_click)

    def _on_click(self, _event=None):
        sel = self.listbox.curselection()
        if sel:
            self.selected = sel[0]
            if self.on_accept:
                self.on_accept()


# ── Login frame ───────────────────────────────────────────────────────────────

class LoginFrame(ctk.CTkFrame):

    def __init__(self, parent, on_submit, on_error_clear=None):
        super().__init__(parent, corner_radius=16, fg_color=C_BG_DARK, width=400)
        self._on_submit = on_submit
        self._build()

    def _build(self):
        # Logo / title
        ctk.CTkLabel(
            self, text="ICS Chat",
            font=ctk.CTkFont(size=32, weight="bold"),
        ).pack(pady=(36, 4))
        ctk.CTkLabel(
            self, text="NYU Shanghai  ·  ICS Course Project",
            font=ctk.CTkFont(size=12),
            text_color=C_MUTED,
        ).pack(pady=(0, 28))

        # Mode toggle
        self.mode_var = ctk.StringVar(value="login")
        seg = ctk.CTkSegmentedButton(
            self, values=["Login", "Sign Up"],
            variable=self.mode_var,
            width=280,
        )
        # map display value → action key
        seg.configure(command=lambda v: None)
        seg.pack(pady=(0, 20))

        # Fields
        ctk.CTkLabel(self, text="Username", anchor="w", width=280).pack(padx=60, anchor="w")
        self.username = ctk.CTkEntry(self, width=280, placeholder_text="e.g. Shaheer")
        self.username.pack(pady=(2, 12), padx=60)

        ctk.CTkLabel(self, text="Password", anchor="w", width=280).pack(padx=60, anchor="w")
        self.password = ctk.CTkEntry(self, width=280, placeholder_text="Your password", show="*")
        self.password.pack(pady=(2, 20), padx=60)

        # Show/hide password toggle
        self.show_pw = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            self, text="Show password",
            variable=self.show_pw,
            command=self._toggle_pw,
            font=ctk.CTkFont(size=11),
            text_color=C_MUTED,
        ).pack(anchor="w", padx=62, pady=(0, 14))

        # Submit button
        self.submit_btn = ctk.CTkButton(
            self, text="Continue →", width=280,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self.submit,
        )
        self.submit_btn.pack(padx=60)

        # Error / status label
        self.status_lbl = ctk.CTkLabel(
            self, text="", text_color=C_RED,
            font=ctk.CTkFont(size=12),
            wraplength=280,
        )
        self.status_lbl.pack(pady=(10, 4))

        # Key bindings
        self.password.bind("<Return>", lambda _: self.submit())
        self.username.bind("<Return>", lambda _: self.password.focus_set())
        self.username.focus_set()

    def _toggle_pw(self):
        self.password.configure(show="" if self.show_pw.get() else "*")

    def submit(self):
        username = self.username.get().strip()
        password = self.password.get()
        if not username:
            self.show_error("Username cannot be empty.")
            return
        if not password:
            self.show_error("Password cannot be empty.")
            return
        mode = "login" if self.mode_var.get() == "Login" else "signup"
        self.submit_btn.configure(state="disabled", text="Connecting…")
        self.status_lbl.configure(text="", text_color=C_MUTED)
        self._on_submit(mode, username, password)

    def show_error(self, msg: str):
        self.submit_btn.configure(state="normal", text="Continue →")
        self.status_lbl.configure(text=msg, text_color=C_RED)

    def show_info(self, msg: str):
        self.status_lbl.configure(text=msg, text_color=C_MUTED)


# ── Main application ──────────────────────────────────────────────────────────

class ChatApp:

    def __init__(self, root: ctk.CTk, server_addr):
        self.root = root
        self.server_addr = server_addr
        self.backend: GUIBackend | None = None
        self.output_q: queue.Queue = queue.Queue()
        self.input_q:  queue.Queue = queue.Queue()
        self.ac = AutocompletePopup(root, on_accept=self._ac_accept)
        self.ttt_window = None
        
        root.title("ICS Chat")
        root.geometry("1080x760")
        root.minsize(820, 560)
        root.configure(fg_color=C_BG_DARK)

        self._show_login()

    # ── Login phase ───────────────────────────────────────────────────────────

    def _show_login(self):
        self._login_frame = LoginFrame(self.root, on_submit=self._attempt_login)
        self._login_frame.place(relx=0.5, rely=0.5, anchor="center", relheight=0.95)

    def _attempt_login(self, mode: str, username: str, password: str):
        """Called by LoginFrame on submit — runs in a thread so the UI stays responsive."""
        def _worker():
            backend = GUIBackend(self.server_addr)
            try:
                backend.connect()
                ok, err = backend.attempt_auth(mode, username, password)
            except ConnectionRefusedError:
                self.root.after(0, lambda: self._login_frame.show_error(
                    "Cannot reach server. Is chat_server.py running?"))
                return
            except Exception as e:
                self.root.after(0, lambda: self._login_frame.show_error(str(e)))
                return

            if ok:
                self.backend = backend
                self.root.after(0, self._transition_to_chat)
            else:
                self.root.after(0, lambda: self._login_frame.show_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _transition_to_chat(self):
        self._login_frame.destroy()
        self._build_chat_ui()
        # Start backend loop
        threading.Thread(
            target=self.backend.run_chat_loop,
            args=(self.output_q, self.input_q),
            daemon=True,
        ).start()
        # Start polling for output
        self.root.after(150, self._poll_output)

    # ── Chat UI ───────────────────────────────────────────────────────────────

    def _build_chat_ui(self):
        # Top-level container
        container = ctk.CTkFrame(self.root, corner_radius=0, fg_color=C_BG_DARK)
        container.pack(fill="both", expand=True)

        # ── Sidebar ──────────────────────────────────────────────────────────
        sidebar = ctk.CTkFrame(container, width=230, corner_radius=0, fg_color=C_BG_DARK)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        ctk.CTkLabel(
            sidebar, text="ICS Chat",
            font=ctk.CTkFont(size=21, weight="bold"),
            text_color=C_ACCENT,
        ).pack(pady=(16, 2), padx=12, anchor="w")

        ctk.CTkLabel(
            sidebar, text="NYU Shanghai",
            font=ctk.CTkFont(size=12), text_color=C_MUTED,
        ).pack(padx=14, anchor="w", pady=(0, 16))

        ctk.CTkLabel(
            sidebar, text="Signed in as",
            font=ctk.CTkFont(size=12), text_color=C_MUTED,
        ).pack(padx=14, anchor="w")
        ctk.CTkLabel(
            sidebar,
            text=self.backend.name,
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=C_GREEN,
        ).pack(padx=14, anchor="w", pady=(0, 20))

        ctk.CTkLabel(
            sidebar, text="COMMANDS",
            font=ctk.CTkFont(size=12, weight="bold"), text_color=C_MUTED,
        ).pack(padx=14, anchor="w", pady=(0, 4))

        for cmd, _ in SLASH_COMMANDS:
            ctk.CTkLabel(
                sidebar, text=cmd,
                font=ctk.CTkFont(size=13, family="Consolas"),
                text_color=C_ACCENT, anchor="w",
            ).pack(padx=18, anchor="w", pady=2)

        ctk.CTkButton(
            sidebar,
            text="Tic Tac Toe",
            height=30,
            fg_color="#57068C",
            hover_color="#6f1aa3",
            command=self._start_ttt,
        ).pack(fill="x", padx=14, pady=(14, 6))

        ctk.CTkButton(
            sidebar,
            text="Add Qilin AI",
            height=30,
            fg_color=C_BG_INPUT,
            hover_color="#4f545c",
            command=self._add_ai_client,
        ).pack(fill="x", padx=14, pady=(0, 6))

        ctk.CTkLabel(
            sidebar,
            text="\nType  /  to autocomplete",
            font=ctk.CTkFont(size=12), text_color=C_MUTED,
            wraplength=190, justify="left",
        ).pack(padx=14, anchor="w", pady=(8, 0))

        # ── Separator ────────────────────────────────────────────────────────
        tk.Frame(container, bg="#23272a", width=1).pack(side="left", fill="y")

        # ── Main chat area ───────────────────────────────────────────────────
        main = ctk.CTkFrame(container, corner_radius=0, fg_color=C_BG)
        main.pack(side="left", fill="both", expand=True)

        # Chat title bar
        title_bar = ctk.CTkFrame(main, height=44, corner_radius=0, fg_color="#2f3136")
        title_bar.pack(fill="x")
        title_bar.pack_propagate(False)
        ctk.CTkLabel(
            title_bar, text="# general",
            font=ctk.CTkFont(size=17, weight="bold"), text_color=C_FG,
        ).pack(side="left", padx=16, pady=10)

        self._status_lbl = ctk.CTkLabel(
            title_bar, text="",
            font=ctk.CTkFont(size=13), text_color=C_ORANGE,
        )
        self._status_lbl.pack(side="right", padx=16)

        # Chat display (plain tk.Text for rich tag support)
        disp_frame = ctk.CTkFrame(main, corner_radius=0, fg_color=C_BG)
        disp_frame.pack(fill="both", expand=True, padx=0, pady=0)

        self.chat_text = tk.Text(
            disp_frame,
            bg=C_BG, fg=C_FG,
            font=("Segoe UI", 15),
            wrap="word",
            state="disabled",
            relief="flat",
            borderwidth=0,
            padx=20, pady=14,
            insertbackground=C_FG,
            selectbackground=C_ACCENT,
            cursor="arrow",
        )
        scrollbar = ctk.CTkScrollbar(disp_frame, command=self.chat_text.yview)
        self.chat_text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.chat_text.pack(side="left", fill="both", expand=True)

        # Define colour tags
        self.chat_text.tag_configure("own",       foreground=C_ACCENT,  font=("Consolas", 12, "bold"))
        self.chat_text.tag_configure("peer",      foreground=C_WHITE,   font=("Consolas", 12, "bold"))
        self.chat_text.tag_configure("sentiment", foreground=C_ORANGE,  font=("Segoe UI Emoji", 11, "italic"))
        self.chat_text.tag_configure("url",       foreground=C_ACCENT,  font=("Consolas", 12, "underline"))
        self.chat_text.tag_configure("error",     foreground=C_RED,     font=("Consolas", 11))
        self.chat_text.tag_configure("success",   foreground=C_GREEN,   font=("Segoe UI Emoji", 11))
        self.chat_text.tag_configure("system",    foreground=C_MUTED,   font=("Consolas", 11, "italic"))
        self.chat_text.tag_configure("poem",      foreground="#b9bbbe",  font=("Consolas", 11))
        self.chat_text.tag_configure("emoji",     foreground=C_FG,      font=("Segoe UI Emoji", 12))

        # Keep strong references so PhotoImages aren't garbage-collected
        self._image_refs: list = []
        self.chat_text.tag_configure("own",       foreground=C_ACCENT,  font=("Segoe UI", 15, "bold"), spacing3=7)
        self.chat_text.tag_configure("peer",      foreground=C_WHITE,   font=("Segoe UI", 15, "bold"), spacing3=7)
        self.chat_text.tag_configure("sentiment", foreground=C_ORANGE,  font=("Segoe UI", 13, "italic"), spacing3=7)
        self.chat_text.tag_configure("url",       foreground=C_ACCENT,  font=("Segoe UI", 15, "underline"), spacing3=7)
        self.chat_text.tag_configure("error",     foreground=C_RED,     font=("Segoe UI", 14), spacing3=7)
        self.chat_text.tag_configure("success",   foreground=C_GREEN,   font=("Segoe UI", 14), spacing3=7)
        self.chat_text.tag_configure("system",    foreground=C_MUTED,   font=("Segoe UI", 13, "italic"), spacing3=7)
        self.chat_text.tag_configure("poem",      foreground="#b9bbbe",  font=("Consolas", 13), spacing3=7)

        # Welcome banner
        self._append(f"  Welcome, {self.backend.name}!  Type / for commands.\n", "success")

        # ── Input bar ────────────────────────────────────────────────────────
        input_outer = ctk.CTkFrame(main, corner_radius=0, fg_color=C_BG, height=72)
        input_outer.pack(fill="x", padx=16, pady=(4, 12))
        input_outer.pack_propagate(False)

        input_row = ctk.CTkFrame(input_outer, corner_radius=8, fg_color=C_BG_INPUT)
        input_row.pack(fill="both", expand=True)

        self._input_var = tk.StringVar()
        self.entry = ctk.CTkEntry(
            input_row,
            textvariable=self._input_var,
            placeholder_text='Message  (type "/" for commands)',
            font=ctk.CTkFont(size=16, family="Segoe UI"),
            fg_color=C_BG_INPUT,
            border_width=0,
            text_color=C_FG,
        )
        self.entry.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=4)

        send_btn = ctk.CTkButton(
            input_row, text="Send",
            width=92,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=C_ACCENT,
            hover_color="#5b6eae",
            command=self._send,
        )
        send_btn.pack(side="right", padx=6, pady=6)

        # Key bindings
        self.entry.bind("<Return>",     self._send)
        self.entry.bind("<KeyRelease>", self._on_key)
        self.entry.bind("<Up>",         lambda _: (self.ac.move(-1), "break")[1])
        self.entry.bind("<Down>",       lambda _: (self.ac.move(1),  "break")[1])
        self.entry.bind("<Tab>",        self._ac_accept)
        self.entry.bind("<Escape>",     lambda _: self.ac.hide())
        self.entry.focus_set()

    # ── Autocomplete handlers ─────────────────────────────────────────────────

    def _on_key(self, event):
        if event.keysym in ("Up", "Down", "Return", "Tab", "Escape"):
            return
        text = self._input_var.get()
        mention_query = text.strip().lower()
        if text.startswith("@") and " " not in text and "@qilin".startswith(mention_query):
            self.ac.update(self.entry, [("@Qilin", "Ask Qilin AI")])
        elif text.startswith("/"):
            query = text[1:].lower()
            filtered = [
                (c, d) for c, d in SLASH_COMMANDS
                if c[1:].lower().startswith(query)
            ]
            self.ac.update(self.entry, filtered)
        else:
            self.ac.hide()

    def _ac_accept(self, _event=None):
        cmd = self.ac.accept()
        if cmd:
            self._input_var.set(cmd + " ")
            self.entry.icursor("end")
            self.ac.hide()
            self.entry.focus_set()
        return "break"

    # ── Sending messages ──────────────────────────────────────────────────────

    def _send(self, _event=None):
        if self.ac.is_visible():
            return self._ac_accept()
        raw = self._input_var.get().strip()
        if not raw:
            return
        self._input_var.set("")
        self.ac.hide()

        # Strip leading slash before passing to SM
        text = raw[1:] if raw.startswith("/") else raw

        # Echo own message in chat
        self._append(f"[{self.backend.name}]  {text}\n", "own")

        if text.lower() == "ttt":
            self._start_ttt()
            return

        if text.lower().startswith("botpersonality "):
            personality = text.split(" ", 1)[1].strip()
            try:
                from chat_bot import set_bot_personality
                set_bot_personality("general", personality)
                self._append(f"Qilin AI personality set to: {personality}\n", "success")
            except Exception as e:
                self._append(f"AI error: {str(e)}\n", "error")
            return
        
        if "@Qilin" in text:
            self.input_q.put(text)

            def run_ai():
                try:
                    from chat_bot import ask_bot

                    # remove @Qilin from message
                    clean_text = text.replace("@Qilin", "").strip()

                    # ask AI
                    reply = ask_bot(
                        "general",
                        self.backend.name,
                        clean_text
                    )

                    # show AI reply in chat
                    bot_line = f"Qilin AI: {reply}"
                    self._append(bot_line + "\n", "peer")
                    self.input_q.put(bot_line)

                except Exception as e:
                    self._append(f"AI error: {str(e)}\n", "error")

            threading.Thread(target=run_ai, daemon=True).start()
            return                       
        self.input_q.put(text)

    def _start_ttt(self):
        self._ensure_ttt_window()
        self.input_q.put("ttt")

    def _add_ai_client(self):
        self._append("Qilin AI joined the chat. Mention @Qilin to ask the AI client.\n", "success")
        self._input_var.set("@Qilin ")
        self.entry.focus_set()
        self.entry.icursor("end")

    def _ensure_ttt_window(self):
        from chat_game import TicTacToeWindow

        if self.ttt_window and self.ttt_window.exists():
            self.ttt_window.lift()
            return

        self.ttt_window = TicTacToeWindow(
            self.root,
            self.backend.name,
            send_move=lambda cell: self.input_q.put(f"ttt_move {cell}"),
            start_new=lambda: self.input_q.put("ttt"),
        )

    def _handle_ttt_event(self, event):
        self._ensure_ttt_window()
        self.ttt_window.update_state(event)

    # ── Output polling ────────────────────────────────────────────────────────

    def _poll_output(self):
        while True:
            try:
                item = self.output_q.get_nowait()
                if isinstance(item, dict) and item.get("type") == "ttt":
                    self._handle_ttt_event(item["event"])
                else:
                    self._display(item)
            except queue.Empty:
                break
        if hasattr(self, '_status_lbl'):
            if self.backend and self.backend.processing:
                self._status_lbl.configure(text="⏳ Processing...")
            else:
                self._status_lbl.configure(text="")
        self.root.after(150, self._poll_output)

    def _display(self, text: str):
        """Route each line to the appropriate colour tag."""
        in_poem = False
        for line in text.split("\n"):
            if not line:
                self._append("\n")
                continue

            # Sentiment line
            if line.startswith("  [") and any(e in line for e in ("😊", "😡", "😐", "😢")):
                self._append(line + "\n", "sentiment")
            # Image URL — fetch and embed inline
            elif line.startswith("Image URL:"):
                url = line[len("Image URL:"):].strip()
                self._append("Image URL: ", "url")
                self._append(url + "\n", "url")
                self._fetch_and_show_image(url)
            # Error / failure
            elif any(k in line.lower() for k in ("failed", "error", "cannot", "not found", "unsuccessful")):
                self._append(line + "\n", "error")
            # Success / welcome
            elif any(k in line for k in ("Welcome", "connected", "Account created", "Chat away")):
                self._append_with_emoji(line + "\n", "success")
            # Peer message (exchange from another user — starts with their name + ":")
            elif ": " in line and not line.startswith("[You]") and not line.startswith("  "):
                parts = line.split(": ", 1)
                self._append(parts[0] + ": ", "peer")
                self._append_with_emoji(parts[1] + "\n")
            # System / menu / misc
            elif line.startswith("++++ Choose") or line.startswith("        "):
                self._append(line + "\n", "system")
            # Roman-numeral poem lines (heading like "XVIII." or content)
            elif in_poem or (len(line) < 8 and line.endswith(".")):
                in_poem = True
                self._append(line + "\n", "poem")
            else:
                self._append_with_emoji(line + "\n")

    def _append(self, text: str, tag: str | None = None):
        self.chat_text.configure(state="normal")
        if tag:
            self.chat_text.insert("end", text, tag)
        else:
            self.chat_text.insert("end", text)
        self.chat_text.configure(state="disabled")
        self.chat_text.see("end")

    def _append_with_emoji(self, text: str, base_tag: str | None = None):
        """Insert text using the emoji font for segments that contain emoji codepoints."""
        import unicodedata
        self.chat_text.configure(state="normal")
        segment = ""
        segment_has_emoji = False
        for ch in text:
            cat = unicodedata.category(ch)
            is_emoji = (
                cat in ("So", "Sm")
                or "\U0001F000" <= ch <= "\U0001FAFF"
                or ch in "☀☁☂☃☄☎☔☕♈♉♊♋♌♍♎♏♐♑♒♓♠♣♥♦♨♻♿⚓⚡⚪⚫⚽⚾⛄⛅⛎⛔⛪⛲⛳⛵⛺⛽✂✅✈✉✊✋✌✏✒✔✖✨✳✴❄❇❌❎❓❔❕❗❤➕➖➗➡➰➿⤴⤵⬅⬆⬇⬛⬜⭐⭕〰〽㊗㊙"
            )
            if is_emoji != segment_has_emoji and segment:
                tag_to_use = "emoji" if segment_has_emoji else base_tag
                if tag_to_use:
                    self.chat_text.insert("end", segment, tag_to_use)
                else:
                    self.chat_text.insert("end", segment)
                segment = ""
            segment += ch
            segment_has_emoji = is_emoji
        if segment:
            tag_to_use = "emoji" if segment_has_emoji else base_tag
            if tag_to_use:
                self.chat_text.insert("end", segment, tag_to_use)
            else:
                self.chat_text.insert("end", segment)
        self.chat_text.configure(state="disabled")
        self.chat_text.see("end")

    def _fetch_and_show_image(self, url: str):
        """Download image from url and embed it in the chat widget (runs in background)."""
        def _worker():
            try:
                with urllib.request.urlopen(url, timeout=15) as resp:
                    data = resp.read()
                img_data = io.BytesIO(data)
                # Use PIL if available for better format support, else fall back to tk.PhotoImage (PNG only)
                try:
                    from PIL import Image as PILImage, ImageTk
                    pil_img = PILImage.open(img_data)
                    # Scale down to max 400px wide so it fits in the chat panel
                    max_w = 400
                    w, h = pil_img.size
                    if w > max_w:
                        pil_img = pil_img.resize((max_w, int(h * max_w / w)), PILImage.LANCZOS)
                    photo = ImageTk.PhotoImage(pil_img)
                except ImportError:
                    photo = tk.PhotoImage(data=data)
                self.root.after(0, lambda p=photo: self._insert_image(p))
            except Exception as exc:
                self.root.after(0, lambda e=exc: self._append(f"  [Could not load image: {e}]\n", "error"))

        threading.Thread(target=_worker, daemon=True).start()

    def _insert_image(self, photo):
        """Embed a PhotoImage into the chat text widget."""
        self._image_refs.append(photo)  # prevent GC
        self.chat_text.configure(state="normal")
        self.chat_text.image_create("end", image=photo, padx=8, pady=4)
        self.chat_text.insert("end", "\n")
        self.chat_text.configure(state="disabled")
        self.chat_text.see("end")


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="ICS Chat GUI Client")
    parser.add_argument("-d", type=str, default=None, help="Server IP address")
    args = parser.parse_args()

    import socket as _s
    ip = args.d if args.d else _s.gethostbyname(_s.gethostname())
    server_addr = (ip, CHAT_PORT)

    root = ctk.CTk()
    ChatApp(root, server_addr)
    root.mainloop()


if __name__ == "__main__":
    main()
