import tkinter as tk


NYUSH_VIOLET = "#57068C"
X_BLUE = "#44BBD8"
BG = "#202225"
PANEL = "#2f3136"
CELL = "#36393f"
CELL_ACTIVE = "#40444b"
TEXT = "#dcddde"
MUTED = "#9aa0a6"
GREEN = "#43b581"


class TicTacToeWindow:
    def __init__(self, parent, player_name, send_move, start_new):
        self.parent = parent
        self.player_name = player_name
        self.send_move = send_move
        self.start_new = start_new
        self.state = None

        self.window = tk.Toplevel(parent)
        self.window.title("Tic Tac Toe")
        self.window.geometry("720x760")
        self.window.minsize(720, 760)
        self.window.resizable(False, False)
        self.window.configure(bg=BG)

        self.shell = tk.Frame(self.window, bg=BG)
        self.shell.pack(fill="both", expand=True, padx=22, pady=20)

        self.title = tk.Label(
            self.shell,
            text="Tic Tac Toe",
            bg=BG,
            fg="#ffffff",
            font=("Arial", 22, "bold"),
        )
        self.title.pack(pady=(0, 5))

        self.status = tk.Label(
            self.shell,
            text="Waiting for game state...",
            bg=BG,
            fg=TEXT,
            font=("Arial", 12),
            wraplength=640,
            justify="center",
        )
        self.status.pack(pady=(0, 14))

        self.legend = tk.Frame(self.shell, bg=BG)
        self.legend.pack(pady=(0, 14))
        tk.Label(
            self.legend,
            text="X",
            bg=BG,
            fg=X_BLUE,
            font=("Arial", 13, "bold"),
        ).pack(side="left")
        tk.Label(
            self.legend,
            text=" first player    ",
            bg=BG,
            fg=MUTED,
            font=("Arial", 11),
        ).pack(side="left")
        tk.Label(
            self.legend,
            text="O",
            bg=BG,
            fg=NYUSH_VIOLET,
            font=("Arial", 13, "bold"),
        ).pack(side="left")
        tk.Label(
            self.legend,
            text=" NYU Shanghai violet",
            bg=BG,
            fg=MUTED,
            font=("Arial", 11),
        ).pack(side="left")

        self.board_frame = tk.Frame(self.shell, bg=PANEL, width=600, height=600, padx=12, pady=12)
        self.board_frame.pack()
        self.board_frame.grid_propagate(False)
        for grid_idx in range(3):
            self.board_frame.grid_columnconfigure(grid_idx, minsize=188, weight=1, uniform="ttt")
            self.board_frame.grid_rowconfigure(grid_idx, minsize=188, weight=1, uniform="ttt")
        self.buttons = []
        for idx in range(9):
            btn = tk.Button(
                self.board_frame,
                text="",
                bg=CELL,
                fg="#ffffff",
                activebackground=CELL_ACTIVE,
                activeforeground="#ffffff",
                font=("Arial", 66, "bold"),
                relief="flat",
                bd=0,
                command=lambda cell=idx: self._click(cell),
            )
            btn.grid(row=idx // 3, column=idx % 3, padx=7, pady=7, sticky="nsew")
            self.buttons.append(btn)

        self.result = tk.Label(
            self.shell,
            text="",
            bg=BG,
            fg=GREEN,
            font=("Arial", 15, "bold"),
            wraplength=640,
            justify="center",
        )
        self.result.pack(pady=(16, 0))

        self.footer = tk.Label(
            self.shell,
            text="Connect to one peer, then start a game.",
            bg=BG,
            fg=MUTED,
            font=("Arial", 10),
        )
        self.footer.pack(pady=(14, 0))

        self.new_btn = tk.Button(
            self.shell,
            text="New Game",
            bg=GREEN,
            fg="#ffffff",
            activebackground="#369368",
            activeforeground="#ffffff",
            font=("Arial", 12, "bold"),
            relief="flat",
            bd=0,
            command=self.start_new,
        )
        self.new_btn.pack(pady=18, ipadx=28, ipady=8)

    def update_state(self, state):
        self.state = state
        players = state.get("players", [])
        mark = ""
        if players:
            mark = "X" if self.player_name == players[0] else "O"
        turn = state.get("turn", "")
        msg = state.get("msg", "")
        opponent = next((p for p in players if p != self.player_name), "peer")
        if state.get("over"):
            text = f"Game over. You were {mark}."
            if state.get("winner"):
                result_text = f"{state['winner']} has won!"
            else:
                result_text = "The game ended in a draw."
        else:
            text = f"{msg} You are {mark}. " + ("Your move." if turn == self.player_name else "Waiting.")
            result_text = ""
        self.status.configure(text=text)
        self.result.configure(text=result_text)
        self.footer.configure(text=f"You: {self.player_name}    Opponent: {opponent}")

        for idx, value in enumerate(state.get("board", [""] * 9)):
            color = X_BLUE if value == "X" else NYUSH_VIOLET if value == "O" else "#ffffff"
            self.buttons[idx].configure(
                text=value,
                fg=color,
                state="normal" if self._can_move(idx) else "disabled",
                disabledforeground=color,
                bg=CELL_ACTIVE if self._can_move(idx) else CELL,
            )

    def lift(self):
        self.window.deiconify()
        self.window.lift()

    def exists(self):
        return self.window.winfo_exists()

    def _can_move(self, idx):
        if not self.state or self.state.get("over"):
            return False
        return self.state.get("turn") == self.player_name and not self.state["board"][idx]

    def _click(self, idx):
        if self._can_move(idx):
            self.send_move(idx)
