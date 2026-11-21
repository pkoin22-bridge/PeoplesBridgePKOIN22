// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ERC721} from "@openzeppelin/contracts/token/ERC721/ERC721.sol";
import {INonfungiblePositionManager} from "../src/NoWithdrawLiquidityVault.sol";

contract MockPositionManager is ERC721, INonfungiblePositionManager {
    struct PositionData {
        address token0;
        address token1;
        uint128 liquidity;
        uint128 owed0;
        uint128 owed1;
    }

    mapping(uint256 => PositionData) public mockPositions;

    constructor() ERC721("Mock Uniswap V3 Positions", "UNI-V3-POS") {}

    function mintMockPosition(address to, uint256 tokenId, address token0, address token1, uint128 liquidity) external {
        _mint(to, tokenId);
        mockPositions[tokenId] = PositionData(token0, token1, liquidity, 0, 0);
    }

    function accrueMockFees(uint256 tokenId, uint128 fee0, uint128 fee1) external {
        mockPositions[tokenId].owed0 += fee0;
        mockPositions[tokenId].owed1 += fee1;
    }

    function positions(uint256 tokenId) external view override returns (
        uint96, address, address token0, address token1,
        uint24, int24, int24, uint128 liquidity,
        uint256, uint256, uint128 tokensOwed0, uint128 tokensOwed1
    ) {
        PositionData memory p = mockPositions[tokenId];
        return (0, address(0), p.token0, p.token1, 10000, -100, 100, p.liquidity, 0, 0, p.owed0, p.owed1);
    }

    function collect(CollectParams calldata params) external payable override returns (uint256 amount0, uint256 amount1) {
        require(ownerOf(params.tokenId) == msg.sender, "Not NFT owner");
        PositionData storage p = mockPositions[params.tokenId];
        amount0 = p.owed0;
        amount1 = p.owed1;
        p.owed0 = 0;
        p.owed1 = 0;
    }
}

library BastyonMerkleHelper {
    function doubleSha256(bytes memory data) internal pure returns (bytes32) {
        return sha256(abi.encodePacked(sha256(data)));
    }

    function makeLeaf(bytes32 txHashLE, address recipient, uint256 amount) internal pure returns (bytes32) {
        return doubleSha256(abi.encodePacked(txHashLE, recipient, amount));
    }

    function hashPair(bytes32 left, bytes32 right) internal pure returns (bytes32) {
        return doubleSha256(abi.encodePacked(left, right));
    }
}
