// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {IERC721Receiver} from "@openzeppelin/contracts/token/ERC721/IERC721Receiver.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";

interface INonfungiblePositionManager {
    struct CollectParams {
        uint256 tokenId;
        address recipient;
        uint128 amount0Max;
        uint128 amount1Max;
    }

    function positions(uint256 tokenId)
        external
        view
        returns (
            uint96 nonce, address operator, address token0, address token1,
            uint24 fee, int24 tickLower, int24 tickUpper, uint128 liquidity,
            uint256 feeGrowthInside0LastX128, uint256 feeGrowthInside1LastX128,
            uint128 tokensOwed0, uint128 tokensOwed1
        );

    function collect(CollectParams calldata params)
        external
        payable
        returns (uint256 amount0, uint256 amount1);
}

contract NoWithdrawLiquidityVault is IERC721Receiver, ReentrancyGuard {
    address public constant OP_WETH = 0x4200000000000000000000000000000000000006;
    address public constant OP_DAI  = 0xDA10009CBd590327Ac5c6c92a70604Bfa315317D;

    /// @notice Минимальная ширина восходящего ценового коридора в тиках Uniswap v3 (46000 тиков ≈ 100x роста цены)
    int24 public constant MIN_CORRIDOR_TICKS = 46000;

    INonfungiblePositionManager public immutable positionManager;
    address public immutable wPkoinToken;
    address public feeRecipient;

    struct CorridorInfo {
        int24 tickLower;
        int24 tickUpper;
        uint24 fee;
    }

    uint256[] public lockedPositionIds;
    mapping(uint256 => bool) public isPositionLocked;
    mapping(uint256 => CorridorInfo) public lockedCorridors;

    event PositionLockedForever(
        uint256 indexed tokenId,
        address indexed token0,
        address indexed token1,
        int24 tickLower,
        int24 tickUpper,
        uint128 liquidity
    );
    event FeesCollected(uint256 indexed tokenId, address indexed recipient, uint256 amount0, uint256 amount1);
    event FeeRecipientUpdated(address indexed oldRecipient, address indexed newRecipient);

    constructor(address _positionManager, address _wPkoinToken, address _feeRecipient) {
        require(_positionManager != address(0), "Vault: Invalid manager");
        require(_wPkoinToken != address(0), "Vault: Invalid wPKOIN");
        require(_feeRecipient != address(0), "Vault: Invalid recipient");

        positionManager = INonfungiblePositionManager(_positionManager);
        wPkoinToken = _wPkoinToken;
        feeRecipient = _feeRecipient;
    }

    function onERC721Received(address, address, uint256 tokenId, bytes calldata) external override returns (bytes4) {
        require(msg.sender == address(positionManager), "Vault: Only official PositionManager");
        require(!isPositionLocked[tokenId], "Vault: Already locked");

        (
            , , address token0, address token1,
            uint24 fee, int24 tickLower, int24 tickUpper, uint128 liquidity,
            , , ,
        ) = positionManager.positions(tokenId);

        require(liquidity > 0, "Vault: Zero liquidity");
        require(tickUpper - tickLower >= MIN_CORRIDOR_TICKS, "Vault: Ascending corridor too narrow (<100x)");

        bool validPair = (token0 == wPkoinToken && (token1 == OP_WETH || token1 == OP_DAI)) ||
                         (token1 == wPkoinToken && (token0 == OP_WETH || token0 == OP_DAI));
        require(validPair, "Vault: Only wPKOIN/WETH or wPKOIN/DAI allowed");

        isPositionLocked[tokenId] = true;
        lockedCorridors[tokenId] = CorridorInfo({tickLower: tickLower, tickUpper: tickUpper, fee: fee});
        lockedPositionIds.push(tokenId);

        emit PositionLockedForever(tokenId, token0, token1, tickLower, tickUpper, liquidity);
        return IERC721Receiver.onERC721Received.selector;
    }

    function collectFees(uint256 tokenId) external nonReentrant returns (uint256 amount0, uint256 amount1) {
        require(isPositionLocked[tokenId], "Vault: Position not locked");

        INonfungiblePositionManager.CollectParams memory params = INonfungiblePositionManager.CollectParams({
            tokenId: tokenId,
            recipient: feeRecipient,
            amount0Max: type(uint128).max,
            amount1Max: type(uint128).max
        });

        (amount0, amount1) = positionManager.collect(params);
        emit FeesCollected(tokenId, feeRecipient, amount0, amount1);
    }

    function updateFeeRecipient(address _newRecipient) external {
        require(msg.sender == feeRecipient, "Vault: Only feeRecipient");
        require(_newRecipient != address(0), "Vault: Zero address");
        emit FeeRecipientUpdated(feeRecipient, _newRecipient);
        feeRecipient = _newRecipient;
    }

    function getLockedPositionsCount() external view returns (uint256) {
        return lockedPositionIds.length;
    }
}
