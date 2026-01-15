import json
import boto3
import os
from botocore.exceptions import ClientError
from decimal import Decimal
import logging

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Configuration
DYNAMODB_TABLE = os.getenv("DYNAMODB_TABLE") #dynamodb table 

# AWS Clients
dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table(DYNAMODB_TABLE)

# convert DynamoDB items to JSON-serializable format
def decimal_converter(obj):
    """Convert Decimal objects to int/float for JSON serialization"""
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

def lambda_handler(event, context):
    """Main handler for the DocumentDB Lambda function"""
    try:
        logger.info(f"Received event: {json.dumps(event)}")
        
        # Check if this is a JSON-RPC request from the gateway
        if isinstance(event, dict) and 'jsonrpc' in event:
            logger.info("Processing JSON-RPC request from gateway")
            method = event.get('method', '')
            params = event.get('params', {})
            request_id = event.get('id')
            
            # Remove any prefix from the method (e.g., "getdb___" prefix)
            if '___' in method:
                actual_method = method.split('___')[-1]
            else:
                actual_method = method
            
            logger.info(f"JSON-RPC method: {method}, actual method: {actual_method}")
            
            try:
                if actual_method == "get_machines":
                    result = get_all_machines()
                else:
                    result = {"error": f"Unknown method: {actual_method}"}
                
                # Return JSON-RPC response format
                return {
                    "jsonrpc": "2.0",
                    "result": result,
                    "id": request_id
                }
            except Exception as e:
                # Return JSON-RPC error format
                return {
                    "jsonrpc": "2.0",
                    "error": {
                        "code": -32603,
                        "message": str(e)
                    },
                    "id": request_id
                }
        
        # MCP req format
        elif isinstance(event, dict) and 'tool' in event:
            tool_name = event.get('tool')
            arguments = event.get('arguments', {})
            
            logger.info(f"Processing MCP request: tool={tool_name}, arguments={arguments}")
            
            if tool_name == "get_machines":
                return get_all_machines()
            else:
                return {
                    "error": f"Unknown tool: {tool_name}"
                }
        
        # Fallback for direct invocation
        else:
            action = event.get('action', 'get_machines')
            logger.info(f"Processing direct invocation: action={action}")
            
            if action == "get_machines":
                return get_all_machines()
            else:
                return {
                    "error": f"Unknown action: {action}"
                }
            
    except Exception as e:
        logger.error(f"Error in DocumentDB Lambda: {str(e)}")
        
        # Check if we need to return JSON-RPC error format
        if isinstance(event, dict) and 'jsonrpc' in event:
            return {
                "jsonrpc": "2.0",
                "error": {
                    "code": -32603,
                    "message": str(e)
                },
                "id": event.get('id')
            }
        else:
            return {
                "error": str(e)
            }

def get_all_machines():
    """Retrieve all machines from DynamoDB and convert to JSON-serializable format"""
    try:
        logger.info("Scanning DynamoDB table for machines")
        response = table.scan()
        items = response.get('Items', [])

        # Convert Decimal values to int/float for JSON serialization
        json_serializable_items = []
        for item in items:
            json_item = {}
            for key, value in item.items():
                if isinstance(value, Decimal):
                    json_item[key] = int(value) if value % 1 == 0 else float(value)
                else:
                    json_item[key] = value
            json_serializable_items.append(json_item)

        logger.info(f"Found {len(json_serializable_items)} machines")
        return {"machines": json_serializable_items}
    except ClientError as e:
        logger.error(f"DynamoDB Error: {str(e)}")
        return {"machines": []}