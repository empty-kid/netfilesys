from dataclasses import dataclass

@dataclass
class User:
    username: str
    password: str
    

with open("30p_shv.txt", "r") as f:
    username = f.readline().strip()
    password = f.readline().strip()
    PETR_SHV = User(
        username = username,
        password = password
    )