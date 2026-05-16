"""
Created on Tue Jul 22 00:47:05 2014

@author: alina, zzhang
"""

import time
import socket
import select
import sys
import string
import indexer
import json
import pickle as pkl
from chat_utils import *
import chat_group as grp
import chat_auth as auth
from voice_chat import VoiceServer


class Server:
    def __init__(self):
        self.new_clients = []  # list of new sockets of which the user id is not known
        self.logged_name2sock = {}  # dictionary mapping username to socket
        self.logged_sock2name = {}  # dict mapping socket to user name
        self.all_sockets = []
        self.group = grp.Group()
        self.ttt_games = {}
        # start server
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.bind(SERVER)
        self.server.listen(5)
        self.all_sockets.append(self.server)
        # voice server — shares the same group object so it knows who is in each chat
        self.voice_server = VoiceServer(self.group)
        self.voice_server.start()
        # initialize past chat indices
        self.indices = {}
        # sonnet
        self.sonnet = indexer.PIndex("AllSonnets.txt")

    def new_client(self, sock):
        # add to all sockets and to new clients
        print('new client...')
        sock.setblocking(0)
        self.new_clients.append(sock)
        self.all_sockets.append(sock)

    def _admit_user(self, sock, name):
        """Move a verified user from new_clients into the active logged-in pool."""
        self.new_clients.remove(sock)
        self.logged_name2sock[name] = sock
        self.logged_sock2name[sock] = name
        if name not in self.indices:
            try:
                self.indices[name] = pkl.load(open(name + '.idx', 'rb'))
            except IOError:
                self.indices[name] = indexer.Index(name)
        self.group.join(name)
        print(name + ' logged in')

    def login(self, sock):
        # read the msg that should have login/signup action plus credentials
        try:
            msg = json.loads(myrecv(sock))
            if not msg:
                self.logout(sock)
                return

            action = msg.get("action")
            name = msg.get("name", "").strip()
            password = msg.get("password", "")

            # ------------------------------------------------------------------
            # Signup: create new account
            # ------------------------------------------------------------------
            if action == "signup":
                ok, reason = auth.register(name, password)
                if ok:
                    self._admit_user(sock, name)
                    mysend(sock, json.dumps({"action": "signup", "status": "ok"}))
                else:
                    mysend(sock, json.dumps({"action": "signup", "status": reason}))
                    print(f'signup failed for {name}: {reason}')

            # ------------------------------------------------------------------
            # Login: verify existing account
            # ------------------------------------------------------------------
            elif action == "login":
                if self.group.is_member(name):
                    mysend(sock, json.dumps({"action": "login", "status": "duplicate"}))
                    print(name + ' duplicate login attempt')
                    return
                ok, reason = auth.authenticate(name, password)
                if ok:
                    self._admit_user(sock, name)
                    mysend(sock, json.dumps({"action": "login", "status": "ok"}))
                else:
                    mysend(sock, json.dumps({"action": "login", "status": reason}))
                    print(f'login failed for {name}: {reason}')
            else:
                print('wrong action received:', action)
        except Exception as e:
            print('login error:', e)
            try:
                self.all_sockets.remove(sock)
            except ValueError:
                pass

    def logout(self, sock):
        # remove sock from all lists
        name = self.logged_sock2name[sock]
        pkl.dump(self.indices[name], open(name + '.idx', 'wb'))
        del self.indices[name]
        del self.logged_name2sock[name]
        del self.logged_sock2name[sock]
        self.all_sockets.remove(sock)
        self.group.leave(name)
        self.voice_server.remove_user(name)
        sock.close()

# ==============================================================================
# main command switchboard
# ==============================================================================
    def handle_msg(self, from_sock):
        # read msg code
        msg = myrecv(from_sock)
        if len(msg) > 0:
            # ==============================================================================
            # handle connect request this is implemented for you
            # ==============================================================================
            msg = json.loads(msg)
            if msg["action"] == "connect":
                to_name = msg["target"]
                from_name = self.logged_sock2name[from_sock]
                if to_name == from_name:
                    msg = json.dumps({"action": "connect", "status": "self"})
                # connect to the peer
                elif self.group.is_member(to_name):
                    to_sock = self.logged_name2sock[to_name]
                    self.group.connect(from_name, to_name)
                    the_guys = self.group.list_me(from_name)
                    msg = json.dumps(
                        {"action": "connect", "status": "success"})
                    for g in the_guys[1:]:
                        to_sock = self.logged_name2sock[g]
                        mysend(to_sock, json.dumps(
                            {"action": "connect", "status": "request", "from": from_name}))
                else:
                    msg = json.dumps(
                        {"action": "connect", "status": "no-user"})
                mysend(from_sock, msg)
# ==============================================================================
# handle messeage exchange: IMPLEMENT THIS
# ==============================================================================
            elif msg["action"] == "exchange":
                from_name = self.logged_sock2name[from_sock]
                self.indices[from_name].add_msg_and_index(msg["message"])

                the_guys = self.group.list_me(from_name)[1:]
                for g in the_guys:
                    to_sock = self.logged_name2sock[g]
                    mysend(to_sock, json.dumps({
                        "action": "exchange",
                        "from": from_name,
                        "message": msg["message"]
                    }))

# ==============================================================================
# the "from" guy has had enough (talking to "to")!
# ==============================================================================
            elif msg["action"] == "disconnect":
                from_name = self.logged_sock2name[from_sock]
                the_guys = self.group.list_me(from_name)
                self.group.disconnect(from_name)
                the_guys.remove(from_name)
                if len(the_guys) == 1:  # only one left
                    g = the_guys.pop()
                    to_sock = self.logged_name2sock[g]
                    mysend(to_sock, json.dumps(
                        {"action": "disconnect", "msg": "everyone left, you are alone"}))
# ==============================================================================
#                 listing available peers: IMPLEMENT THIS
# ==============================================================================
            elif msg["action"] == "list":
                msg = self.group.list_all()
                mysend(from_sock, json.dumps(
                    {"action": "list", "results": msg}))
# ==============================================================================
#             retrieve a sonnet : IMPLEMENT THIS
# ==============================================================================
            elif msg["action"] == "poem":
                target = int(msg["target"])
                poem_lines = self.sonnet.get_poem(target)
                poem = "\n".join(poem_lines)
                print('here:\n', poem)
                mysend(from_sock, json.dumps(
                    {"action": "poem", "results": poem}))
# ==============================================================================
#                 time
# ==============================================================================
            elif msg["action"] == "time":
                ctime = time.strftime('%d.%m.%y,%H:%M', time.localtime())
                mysend(from_sock, json.dumps(
                    {"action": "time", "results": ctime}))
# ==============================================================================
#                 search: : IMPLEMENT THIS
# ==============================================================================
            elif msg["action"] == "search":
                from_name = self.logged_sock2name[from_sock]
                results = self.indices[from_name].search(msg["target"])
                search_rslt = "\n".join([f"[{i}] {line}" for i, line in results])
                print('server side search: ' + search_rslt)
                mysend(from_sock, json.dumps(
                    {"action": "search", "results": search_rslt}))

            elif msg["action"] == "ttt_start":
                from_name = self.logged_sock2name[from_sock]
                in_group, group_key = self.group.find_group(from_name)
                if not in_group or len(self.group.chat_grps[group_key]) != 2:
                    mysend(from_sock, json.dumps({
                        "action": "ttt_error",
                        "msg": "Connect to exactly one peer before starting Tic Tac Toe.",
                    }))
                    return
                players = list(self.group.chat_grps[group_key])
                if from_name in players:
                    players.remove(from_name)
                players = [from_name] + players
                self.ttt_games[group_key] = {
                    "players": players,
                    "board": [""] * 9,
                    "turn": players[0],
                    "winner": "",
                    "over": False,
                }
                self._broadcast_ttt_state(group_key, "Tic Tac Toe started.")

            elif msg["action"] == "ttt_move":
                from_name = self.logged_sock2name[from_sock]
                in_group, group_key = self.group.find_group(from_name)
                game = self.ttt_games.get(group_key)
                if not in_group or not game:
                    mysend(from_sock, json.dumps({
                        "action": "ttt_error",
                        "msg": "No Tic Tac Toe game is running in your chat.",
                    }))
                    return
                if game["over"]:
                    mysend(from_sock, json.dumps({
                        "action": "ttt_error",
                        "msg": "That Tic Tac Toe game is over. Start a new one with ttt.",
                    }))
                    return
                if from_name != game["turn"]:
                    mysend(from_sock, json.dumps({
                        "action": "ttt_error",
                        "msg": "Wait for your Tic Tac Toe turn.",
                    }))
                    return
                try:
                    cell = int(msg.get("cell", -1))
                except (TypeError, ValueError):
                    cell = -1
                if cell < 0 or cell > 8 or game["board"][cell]:
                    mysend(from_sock, json.dumps({
                        "action": "ttt_error",
                        "msg": "Choose an empty Tic Tac Toe square.",
                    }))
                    return
                mark = "X" if from_name == game["players"][0] else "O"
                game["board"][cell] = mark
                winner = self._ttt_winner(game["board"])
                if winner:
                    game["winner"] = from_name
                    game["over"] = True
                    self._broadcast_ttt_state(group_key, f"{from_name} wins Tic Tac Toe.")
                elif all(game["board"]):
                    game["over"] = True
                    self._broadcast_ttt_state(group_key, "Tic Tac Toe ended in a draw.")
                else:
                    other = game["players"][1] if from_name == game["players"][0] else game["players"][0]
                    game["turn"] = other
                    self._broadcast_ttt_state(group_key, f"{other}'s turn.")

# ==============================================================================
#                 the "from" guy really, really has had enough
# ==============================================================================

        else:
            # client died unexpectedly
            self.logout(from_sock)

    def _ttt_winner(self, board):
        wins = (
            (0, 1, 2), (3, 4, 5), (6, 7, 8),
            (0, 3, 6), (1, 4, 7), (2, 5, 8),
            (0, 4, 8), (2, 4, 6),
        )
        for a, b, c in wins:
            if board[a] and board[a] == board[b] == board[c]:
                return board[a]
        return ""

    def _broadcast_ttt_state(self, group_key, message):
        game = self.ttt_games[group_key]
        payload = json.dumps({
            "action": "ttt_state",
            "players": game["players"],
            "board": game["board"],
            "turn": game["turn"],
            "winner": game["winner"],
            "over": game["over"],
            "msg": message,
        })
        for name in game["players"]:
            sock = self.logged_name2sock.get(name)
            if sock:
                mysend(sock, payload)

# ==============================================================================
# main loop, loops *forever*
# ==============================================================================
    def run(self):
        print('starting server...')
        while(1):
            read, write, error = select.select(self.all_sockets, [], [])
            print('checking logged clients..')
            for logc in list(self.logged_name2sock.values()):
                if logc in read:
                    self.handle_msg(logc)
            print('checking new clients..')
            for newc in self.new_clients[:]:
                if newc in read:
                    self.login(newc)
            print('checking for new connections..')
            if self.server in read:
                # new client request
                sock, address = self.server.accept()
                self.new_client(sock)


def main():
    server = Server()
    server.run()


if __name__ == '__main__':
    main()
