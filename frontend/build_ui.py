html_code = """<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Народный Мост PKOIN22 — Bastyon &lt;-&gt; Optimism</title>
  <script src="https://cloudflare.com"></script>
  <style>
    :root {
      --bg: #0f172a; --card: #1e293b; --border: #334155;
      --text: #f8fafc; --muted: #94a3b8; --accent: #ef4444;
      --accent-hover: #dc2626; --ok: #22c55e;
    }
    * { box-sizing: border-box; font-family: system-ui, -apple-system, sans-serif; }
    body { margin: 0; background: var(--bg); color: var(--text); display: flex; justify-content: center; padding: 32px 16px; }
    .container { width: 100%; max-width: 520px; }
    .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }
    .title { font-size: 20px; font-weight: 700; }
    .badge { font-size: 12px; background: #334155; padding: 4px 10px; border-radius: 999px; color: #38bdf8; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 20px; margin-bottom: 16px; }
    .row { display: flex; gap: 8px; margin-bottom: 12px; }
    input { width: 100%; padding: 12px; border-radius: 10px; border: 1px solid var(--border); background: #0f172a; color: var(--text); font-size: 14px; outline: none; }
    input:focus { border-color: #38bdf8; }
    button { width: 100%; padding: 12px 16px; border: none; border-radius: 10px; background: var(--accent); color: white; font-weight: 600; font-size: 15px; cursor: pointer; transition: 0.15s; }
    button:hover { background: var(--accent-hover); }
    button.secondary { background: #334155; font-size: 13px; padding: 10px; }
    button.secondary:hover { background: #475569; }
    .tabs { display: flex; gap: 8px; margin-bottom: 16px; }
    .tab { flex: 1; text-align: center; padding: 10px; border-radius: 10px; background: #0f172a; cursor: pointer; font-weight: 600; font-size: 14px; border: 1px solid var(--border); color: var(--muted); }
    .tab.active { background: #334155; color: var(--text); border-color: #64748b; }
    .label { font-size: 13px; color: var(--muted); margin-bottom: 6px; display: block; }
    .mono-box { background: #0f172a; border: 1px dashed #475569; padding: 12px; border-radius: 10px; font-family: monospace; font-size: 13px; word-break: break-all; color: #38bdf8; margin-bottom: 10px; }
    .status { font-size: 13px; margin-top: 12px; line-height: 1.4; color: #cbd5e1; }
    .hidden { display: none; }
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <div class="title">Народный Мост PKOIN22</div>
        <div style="font-size:12px;color:var(--muted);">Децентрализованный мост 22-из-33</div>
      </div>
      <span class="badge" id="netBadge">Не подключено</span>
    </div>

    <div class="card">
      <label class="label">Адрес контракта PeopleBridgePKOIN22 (Optimism)</label>
      <div class="row">
        <input id="contractAddr" placeholder="0x..." />
        <button class="secondary" style="width:auto;" onclick="saveContract()">OK</button>
      </div>
      <button id="connectBtn" onclick="connectWallet()">Подключить MetaMask / Rabby</button>
      <div id="walletInfo" class="status hidden"></div>
    </div>

    <div class="tabs">
      <div class="tab active" id="tabIn" onclick="switchTab('in')">Bastyon -&gt; Optimism</div>
      <div class="tab" id="tabOut" onclick="switchTab('out')">Optimism -&gt; Bastyon</div>
    </div>

    <div class="card" id="panelIn">
      <label class="label">1. Мультисиг-адрес моста в сети Bastyon (22-of-33)</label>
      <input id="lockAddr" placeholder="Вставьте P-адрес хранилища моста..." style="margin-bottom:12px;" />

      <label class="label">2. Ваш OP_RETURN payload (метка PK22 + ваш EVM-адрес)</label>
      <div class="mono-box" id="opReturnBox">Подключите кошелёк, чтобы сгенерировать payload...</div>
      <button class="secondary" onclick="copyPayload()">Скопировать OP_RETURN HEX</button>

      <div class="status">
        Отправьте PKOIN на адрес хранилища моста с указанным <b>OP_RETURN</b>. После подтверждения блока 22+ оракула автоматически начислят <b>wPKOIN</b> (за вычетом 0.3% комиссии).
      </div>
    </div>

    <div class="card hidden" id="panelOut">
      <div style="display:flex;justify-content:space-between;margin-bottom:12px;font-size:13px;">
        <span style="color:var(--muted);">Доступно к выводу:</span>
        <span id="wpkoinBalance" style="font-weight:700;">0.0 wPKOIN</span>
      </div>

      <label class="label">Сумма wPKOIN для сжигания</label>
      <input id="burnAmount" type="number" step="0.0001" placeholder="Например: 100" style="margin-bottom:12px;" />

      <label class="label">Адрес получателя в сети Bastyon (начинается на P или Z)</label>
      <input id="bastyonDest" placeholder="PGdCA2QDKKdNLgBupMwM8wJ61wDs7PX2nQ" style="margin-bottom:14px;" />

      <button onclick="burnAndRelease()">Сжечь wPKOIN и вывести PKOIN</button>
      <div id="txStatus" class="status"></div>
    </div>
  </div>

  <script>
    const BRIDGE_ABI = [
      "function balanceOf(address owner) view returns (uint256)",
      "function decimals() view returns (uint8)",
      "function burnAndRelease(uint256 amount, string calldata bastyonAddress) external"
    ];

    let provider, signer, userAddress, bridgeContract;

    window.onload = () => {
      const saved = localStorage.getItem("pkoin22_bridge_addr");
      if (saved) document.getElementById("contractAddr").value = saved;
    };

    function saveContract() {
      const addr = document.getElementById("contractAddr").value.trim();
      if (!ethers.isAddress(addr)) return alert("Некорректный EVM-адрес контракта");
      localStorage.setItem("pkoin22_bridge_addr", addr);
      if (signer) initContract();
      alert("Адрес контракта сохранён");
    }

    function switchTab(dir) {
      document.getElementById("tabIn").classList.toggle("active", dir === "in");
      document.getElementById("tabOut").classList.toggle("active", dir === "out");
      document.getElementById("panelIn").classList.toggle("hidden", dir !== "in");
      document.getElementById("panelOut").classList.toggle("hidden", dir !== "out");
    }

    async function connectWallet() {
      if (!window.ethereum) return alert("Установите MetaMask или Rabby Wallet");
      provider = new ethers.BrowserProvider(window.ethereum);
      await provider.send("eth_requestAccounts", []);
      signer = await provider.getSigner();
      userAddress = await signer.getAddress();

      const net = await provider.getNetwork();
      const chainId = Number(net.chainId);
      const badge = document.getElementById("netBadge");
      if (chainId === 10) badge.textContent = "OP Mainnet";
      else if (chainId === 11155420) badge.textContent = "OP Sepolia";
      else badge.textContent = "Chain ID: " + chainId;

      document.getElementById("connectBtn").textContent = "Кошелёк подключён";
      const info = document.getElementById("walletInfo");
      info.classList.remove("hidden");
      info.innerHTML = "Адрес: <b>" + userAddress + "</b>";

      const payload = "504b3232" + userAddress.slice(2).toLowerCase();
      document.getElementById("opReturnBox").textContent = payload;

      await initContract();
    }

    async function initContract() {
      const addr = document.getElementById("contractAddr").value.trim();
      if (!ethers.isAddress(addr) || !signer) return;
      bridgeContract = new ethers.Contract(addr, BRIDGE_ABI, signer);
      await refreshBalance();
    }

    async function refreshBalance() {
      if (!bridgeContract || !userAddress) return;
      try {
        const [bal, dec] = await Promise.all([
          bridgeContract.balanceOf(userAddress),
          bridgeContract.decimals()
        ]);
        document.getElementById("wpkoinBalance").textContent =
          ethers.formatUnits(bal, dec) + " wPKOIN";
      } catch (e) {
        console.error(e);
      }
    }

    function copyPayload() {
      const text = document.getElementById("opReturnBox").textContent;
      if (!text.startsWith("504b3232")) return alert("Сначала подключите кошелёк");
      navigator.clipboard.writeText(text);
      alert("OP_RETURN HEX скопирован в буфер обмена!");
    }

    async function burnAndRelease() {
      const status = document.getElementById("txStatus");
      if (!bridgeContract) return alert("Укажите адрес контракта и подключите кошелёк");

      const amountStr = document.getElementById("burnAmount").value.trim();
      const dest = document.getElementById("bastyonDest").value.trim();

      if (!amountStr || Number(amountStr) <= 0) return alert("Введите корректную сумму");
      if (!dest.startsWith("P") && !dest.startsWith("Z")) {
        return alert("Адрес Bastyon должен начинаться с P или Z");
      }

      try {
        status.textContent = "Подтвердите транзакцию в кошельке...";
        const dec = await bridgeContract.decimals();
        const amountWei = ethers.parseUnits(amountStr, dec);
        const tx = await bridgeContract.burnAndRelease(amountWei, dest);
        status.textContent = "Транзакция отправлена: " + tx.hash + ". Ожидание подтверждения...";
        await tx.wait();
        status.innerHTML = "<span style='color:var(--ok);'>Успешно!</span> wPKOIN сожжены. Оракулы Bastyon отправят нативные PKOIN на <b>" + dest + "</b>.";
        await refreshBalance();
      } catch (err) {
        status.textContent = "Ошибка: " + (err.reason || err.message);
      }
    }
  </script>
</body>
</html>"""

with open("frontend/index.html", "w", encoding="utf-8") as f:
    f.write(html_code)

print("Файл frontend/index.html успешно записан, байт:", len(html_code.encode("utf-8")))
