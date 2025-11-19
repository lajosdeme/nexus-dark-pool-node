import asyncio
import json
import os
from typing import Dict, Optional, Tuple
from web3 import Web3
from web3.middleware import geth_poa_middleware
from dotenv import load_dotenv
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
import hashlib
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

load_dotenv()

class DarkPoolMatcher:
    def __init__(self):
        # Initialize Web3 connection
        self.w3 = Web3(Web3.HTTPProvider(os.getenv('WEB3_PROVIDER_URL')))
        
        # Add PoA middleware if needed (for networks like Polygon)
        self.w3.middleware_onion.inject(geth_poa_middleware, layer=0)
        
        # Set up account
        self.private_key = os.getenv('PRIVATE_KEY')
        self.account = self.w3.eth.account.from_key(self.private_key)
        
        # Contract setup
        self.contract_address = os.getenv('CONTRACT_ADDRESS')
        self.contract = self.load_contract()
        
        # Decryption key from environment
        self.decryption_key = os.getenv('DECRYPTION_KEY').encode()
        
        # In-memory storage for pending orders
        self.pending_orders: Dict[int, Dict] = {}
        
        logger.info(f"DarkPool Matcher initialized for account: {self.account.address}")

    def load_contract(self):
        """Load the DarkPool contract ABI and create contract instance"""
        # Minimal ABI for the functions we need
        contract_abi = [
            {
                "inputs": [{"internalType": "bytes32", "name": "encryptedDetails", "type": "bytes32"}],
                "name": "submitOrder",
                "outputs": [{"internalType": "uint256", "name": "orderId", "type": "uint256"}],
                "stateMutability": "nonpayable",
                "type": "function"
            },
            {
                "inputs": [
                    {"internalType": "uint256", "name": "orderId1", "type": "uint256"},
                    {"internalType": "uint256", "name": "orderId2", "type": "uint256"}
                ],
                "name": "executeMatch",
                "outputs": [],
                "stateMutability": "nonpayable",
                "type": "function"
            },
            {
                "inputs": [{"internalType": "uint256", "name": "", "type": "uint256"}],
                "name": "encryptedOrders",
                "outputs": [
                    {"internalType": "address", "name": "trader", "type": "address"},
                    {"internalType": "bytes32", "name": "encryptedDetails", "type": "bytes32"},
                    {"internalType": "uint256", "name": "timestamp", "type": "uint256"},
                    {"internalType": "bool", "name": "isMatched", "type": "bool"}
                ],
                "stateMutability": "view",
                "type": "function"
            },
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "uint256", "name": "orderId", "type": "uint256"},
                    {"indexed": True, "internalType": "address", "name": "trader", "type": "address"}
                ],
                "name": "OrderSubmitted",
                "type": "event"
            }
        ]
        
        return self.w3.eth.contract(
            address=Web3.to_checksum_address(self.contract_address),
            abi=contract_abi
        )

    def decrypt_order(self, encrypted_data_hex: str) -> Optional[Tuple[str, str, int, int]]:
        """
        Decrypt the encrypted order data
        Expected format: keccak256(abi.encodePacked(tokenIn, tokenOut, amountIn, minAmountOut, salt))
        """
        try:
            # Convert hex string to bytes
            encrypted_bytes = bytes.fromhex(encrypted_data_hex[2:])  # Remove '0x' prefix
            
            # For keccak256 hash, we can't decrypt it as it's a one-way function
            # In a real implementation, you'd use proper encryption like AES
            # This is a placeholder for the actual decryption logic
            
            logger.warning("keccak256 is a one-way function, cannot decrypt. Using mock decryption.")
            
            # Mock decryption - in production, you'd use proper symmetric encryption
            # For now, we'll assume the data is structured in a way we can parse
            # This would need to be adapted based on your actual encryption method
            
            # Placeholder: return mock data for demonstration
            # In reality, you'd need the actual decryption logic here
            return (
                "0xTokenInAddress",  # tokenIn
                "0xTokenOutAddress", # tokenOut
                1000000,             # amountIn
                900000               # minAmountOut
            )
            
        except Exception as e:
            logger.error(f"Decryption failed: {e}")
            return None

    def are_orders_compatible(self, order1: Dict, order2: Dict) -> bool:
        """Check if two orders can be matched"""
        try:
            return (order1['tokenIn'] == order2['tokenOut'] and 
                   order1['tokenOut'] == order2['tokenIn'] and
                   order1['amountIn'] >= order2['minAmountOut'] and
                   order2['amountIn'] >= order1['minAmountOut'])
        except Exception as e:
            logger.error(f"Error checking order compatibility: {e}")
            return False

    async def process_order_submitted(self, event):
        """Process OrderSubmitted event"""
        try:
            order_id = event['args']['orderId']
            trader = event['args']['trader']
            
            logger.info(f"Processing OrderSubmitted: ID={order_id}, Trader={trader}")
            
            # Get encrypted order from blockchain
            encrypted_order = self.contract.functions.encryptedOrders(order_id).call()
            trader_address, encrypted_details_hex, timestamp, is_matched = encrypted_order
            
            # Convert bytes32 to hex string
            encrypted_details_hex = encrypted_details_hex.hex()
            
            # Decrypt order details
            decrypted_data = self.decrypt_order(encrypted_details_hex)
            
            if not decrypted_data:
                logger.error(f"Failed to decrypt order {order_id}")
                return
            
            token_in, token_out, amount_in, min_amount_out = decrypted_data
            
            # Store order in memory
            self.pending_orders[order_id] = {
                'tokenIn': token_in,
                'tokenOut': token_out,
                'amountIn': amount_in,
                'minAmountOut': min_amount_out,
                'trader': trader_address,
                'timestamp': timestamp
            }
            
            logger.info(f"Order {order_id} decrypted and stored: {token_in} -> {token_out}, Amount: {amount_in}")
            
            # Try to find a matching order
            await self.try_match_orders(order_id)
            
        except Exception as e:
            logger.error(f"Error processing OrderSubmitted event: {e}")

    async def try_match_orders(self, new_order_id: int):
        """Try to match the new order with existing pending orders"""
        if new_order_id not in self.pending_orders:
            return
        
        new_order = self.pending_orders[new_order_id]
        
        for existing_order_id, existing_order in self.pending_orders.items():
            if existing_order_id == new_order_id:
                continue
            
            if self.are_orders_compatible(new_order, existing_order):
                logger.info(f"Found compatible orders: {new_order_id} and {existing_order_id}")
                await self.execute_match(new_order_id, existing_order_id)
                return

    async def execute_match(self, order_id1: int, order_id2: int):
        """Execute the match between two orders"""
        try:
            # Build transaction
            transaction = self.contract.functions.executeMatch(order_id1, order_id2).build_transaction({
                'from': self.account.address,
                'nonce': self.w3.eth.get_transaction_count(self.account.address),
                'gas': 200000,
                'gasPrice': self.w3.eth.gas_price
            })
            
            # Sign transaction
            signed_txn = self.w3.eth.account.sign_transaction(transaction, self.private_key)
            
            # Send transaction
            tx_hash = self.w3.eth.send_raw_transaction(signed_txn.rawTransaction)
            
            # Wait for receipt
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
            
            if receipt.status == 1:
                logger.info(f"Successfully matched orders {order_id1} and {order_id2}. TX: {tx_hash.hex()}")
                
                # Remove matched orders from pending
                self.pending_orders.pop(order_id1, None)
                self.pending_orders.pop(order_id2, None)
            else:
                logger.error(f"Transaction failed for orders {order_id1} and {order_id2}")
                
        except Exception as e:
            logger.error(f"Error executing match between {order_id1} and {order_id2}: {e}")

    def create_event_filter(self):
        """Create event filter for OrderSubmitted events"""
        return self.contract.events.OrderSubmitted.create_filter(fromBlock='latest')

    async def event_listener(self):
        """Main event listener loop"""
        logger.info("Starting event listener...")
        
        event_filter = self.create_event_filter()
        
        while True:
            try:
                # Check for new events
                for event in event_filter.get_new_entries():
                    await self.process_order_submitted(event)
                
                # Wait before checking again
                await asyncio.sleep(2)
                
            except Exception as e:
                logger.error(f"Error in event listener: {e}")
                await asyncio.sleep(5)  # Wait longer on error
                
                # Recreate filter in case of connection issues
                try:
                    event_filter = self.create_event_filter()
                except Exception as filter_error:
                    logger.error(f"Error recreating event filter: {filter_error}")

    def run(self):
        """Start the matching service"""
        logger.info("Starting DarkPool Matching Service")
        asyncio.run(self.event_listener())

if __name__ == "__main__":
    matcher = DarkPoolMatcher()
    matcher.run()