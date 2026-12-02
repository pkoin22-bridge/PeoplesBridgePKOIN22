import json
import os
import subprocess
import time
from web3 import Web3
from auto_discover import find_bastyon_cookie
from bastyon_client import BastyonRPC, make_leaf, build_merkle_tree

OUT_DIR = os.path.expanduser("~/pkoin22-bridge/out")

def load_artifact(contract_name: str):
    path = os.path.join(OUT_DIR, f"{contract_name}.sol", f"{contract_name}.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["abi"], data["bytecode"]["object"]

def main():
    print("=== 1. ЗАПУСК ЛОКАЛЬНОГО БЛОКЧЕЙНА OPTIMISM (ANVIL) ===")
    anvil = subprocess.Popen(
        [os.path.expanduser("~/.foundry/bin/anvil"), "--accounts", "30", "--balance", "100", "--silent"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    try:
        w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:8545"))
        assert w3.is_connected(), "Anvil не запустился"

        bastyon = BastyonRPC("http://127.0.0.1:37071", cookie_path=find_bastyon_cookie())
        final_height = bastyon.call("getblockcount") - 6
        genesis_hash = bastyon.call("getblockhash", [0])
        print(f"Живая нода Bastyon подключена: genesis=0x{genesis_hash[:16]}..., finalized_block=#{final_height}")

        it = iter(w3.eth.accounts)
        oracle_mirror = next(it)
        treasury = next(it)
        alice = next(it)
        validators = [next(it) for _ in range(25)]

        print("=== 2. ДЕПЛОЙ КОНТРАКТА PeoplesBridgePKOIN22 В OPTIMISM ===")
        abi, bytecode = load_artifact("PeoplesBridgePKOIN22")
        Bridge = w3.eth.contract(abi=abi, bytecode=bytecode)
        tx_hash = Bridge.constructor(
            oracle_mirror, treasury, bytes.fromhex(genesis_hash)
        ).transact({"from": oracle_mirror})
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
        bridge = w3.eth.contract(address=receipt.contractAddress, abi=abi)
        print(f"Контракт моста развёрнут по адресу: {bridge.address}")

        bridge.functions.depositGasFund().transact({"from": oracle_mirror, "value": w3.to_wei(5, "ether")})
        for idx, val_addr in enumerate(validators):
            hwid = Web3.keccak(text=f"HWID_BASTYON_NODE_{idx}")
            bridge.functions.registerNode(hwid).transact({"from": val_addr, "value": w3.to_wei(0.01, "ether")})
        print(f"Зарегистрировано активных нод Jury: {bridge.functions.currentActiveCount().call()}")

        print("=== 3. СИМУЛЯЦИЯ ДЕПОЗИТА ИЗ BASTYON -> ВЫПУСК wPKOIN ===")
        fake_bastyon_tx_le = bytes.fromhex("ab" * 32)
        deposit_amount = 1000 * 10**18
        leaf = make_leaf(fake_bastyon_tx_le, alice, deposit_amount)
        merkle_root, proofs = build_merkle_tree([leaf])
        proof0 = next(iter(proofs))
        round_id = final_height // 100

        bridge.functions.submitBlockRoot(final_height, merkle_root, round_id).transact({"from": oracle_mirror})
        for val_addr in validators[:22]:
            bridge.functions.processBridgeTransfer(
                fake_bastyon_tx_le, final_height, 0, proof0, alice, deposit_amount, round_id
            ).transact({"from": val_addr})

        alice_bal = bridge.functions.balanceOf(alice).call() / 10**18
        treasury_bal = bridge.functions.balanceOf(treasury).call() / 10**18
        print(f"Баланс Алисы: {alice_bal} wPKOIN | Баланс Казначейства: {treasury_bal} wPKOIN")
        assert alice_bal == 997.0 and treasury_bal == 3.0

        print("=== 4. СИМУЛЯЦИЯ ОБРАТНОГО ВЫВОДА (BURN & RELEASE) ===")
        dest_bastyon = "PGdCA2QDKKdNLgBupMwM8wJ61wDs7PX2nQ"
        burn_tx = bridge.functions.burnAndRelease(500 * 10**18, dest_bastyon).transact({"from": alice})
        burn_receipt = w3.eth.wait_for_transaction_receipt(burn_tx)
        ev = next(iter(bridge.events.ReleaseRequested().process_receipt(burn_receipt)))["args"]
        print(
            f"Перехвачено событие для оракулов Bastyon: nonce={ev['nonce']}, "
            f"сумма={ev['amount']/10**18} PKOIN -> адрес {ev['bastyonAddress']}"
        )
        print("=== СКВОЗНОЙ END-TO-END ТЕСТ ПРОЙДЕН НА 100% ===")

    finally:
        anvil.terminate()

if __name__ == "__main__":
    main()
