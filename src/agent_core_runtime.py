from bedrock_agentcore.runtime import BedrockAgentCoreApp
from strands import Agent
from strands.models import BedrockModel
import requests
import json
import os
import re
import time
import uuid
from datetime import datetime, timedelta
from dotenv import load_dotenv
import boto3
from botocore.exceptions import ClientError
from decimal import Decimal
import pydantic
from typing import Dict, List, Optional, Any, Union

# getting environment variables from .env file
load_dotenv()
app = BedrockAgentCoreApp()

# setting up URLs and config for AWS services
class AWXConfig:
    AWX_GATEWAY_URL = os.getenv("AWX_GATEWAY_URL") #URL of AWX gateway
    DB_GATEWAY_URL = os.getenv("DB_GATEWAY_URL") #URL of DB gateway
    DEFAULT_INVENTORY = "" # here u must put the inventory name from awx that has the job templates (tried in lambda but problems occur)

# storing frequently used data to reduce API calls
class CacheManager:
    cognito_cache = {"token": None, "expires_at": None}
    templates_cache = {"templates": None, "expires_at": None}

# here is authenticating for gateway (cognito)
class AuthManager:
    @staticmethod
    def get_cognito_token():
        # check if we already have a valid token
        if (CacheManager.cognito_cache["token"] and
            CacheManager.cognito_cache["expires_at"] > datetime.utcnow()):
            return CacheManager.cognito_cache["token"]

        # get credentials from environment
        client_id = os.getenv("COGNITO_CLIENT_ID")
        client_secret = os.getenv("COGNITO_CLIENT_SECRET")
        token_url = os.getenv("COGNITO_TOKEN_URL")

        if not all([client_id, client_secret, token_url]):
            return None

        try:
            # request new token from cognito
            data = {
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret
            }

            resp = requests.post(token_url, data=data,
                                headers={"Content-Type": "application/x-www-form-urlencoded"},
                                timeout=10)
            resp.raise_for_status()

            token_data = resp.json()
            # save token for reuse
            CacheManager.cognito_cache["token"] = token_data["access_token"]
            CacheManager.cognito_cache["expires_at"] = datetime.utcnow() + timedelta(
                seconds=token_data.get("expires_in", 3600) - 60)

            return token_data["access_token"]
        except Exception:
            return None

    @staticmethod
    def get_gateway_headers():
        # get headers with auth token for API calls
        token = AuthManager.get_cognito_token()
        if not token:
            return None

        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }

# this handles all communication with the API gateways
class GatewayManager:
    @staticmethod
    def call_gateway(gateway_url, method_name, params=None):
        # get auth headers
        headers = AuthManager.get_gateway_headers()
        if not headers:
            raise Exception("Failed to get gateway headers")

        # prepare the JSON-RPC request
        jsonrpc_payload = {
            "jsonrpc": "2.0",
            "method": method_name,
            "params": params or {},
            "id": str(uuid.uuid4())
        }

        try:
            # make the API call
            response = requests.post(gateway_url, json=jsonrpc_payload, headers=headers, timeout=30)
            
            if response.status_code != 200:
                raise Exception(f"Gateway error: {response.status_code} - {response.text}")
            
            response.raise_for_status()
            result = response.json()
            
            # check if theres an error in the response
            if "error" in result:
                error_code = result["error"].get("code", -1)
                error_message = result["error"].get("message", "Unknown error")
                raise Exception(f"Gateway error {error_code}: {error_message}")
            
            return result.get("result", {})
            
        except Exception as e:
            raise Exception(f"Error calling gateway: {e}")

    @staticmethod
    def get_machines():
        # get all machines from the database (no filtering)
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.DB_GATEWAY_URL, 
                "tools/call",
                {
                    "name": "getdb___get_machines",
                    "arguments": {}
                }
            )
            
            if result.get("isError"):
                content = result.get("content", [])
                error_msg = content[0].get("text", "Unknown error") if content else "Unknown error"
                raise Exception(error_msg)
            
            content = result.get("content", [])
            if not content:
                return []
                
            text_content = content[0].get("text", "")
            if not text_content:
                return []
            
            machines_data = json.loads(text_content)
            machines = machines_data.get("machines", [])
                
            return machines
            
        except Exception:
            return []

    @staticmethod
    def get_machines_by_status(status):
        # get machines filtered by their status
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.DB_GATEWAY_URL, 
                "tools/call",
                {
                    "name": "getdb___filter_machines",
                    "arguments": {"status": status}
                }
            )
            
            if result.get("isError"):
                content = result.get("content", [])
                error_msg = content[0].get("text", "Unknown error") if content else "Unknown error"
                raise Exception(error_msg)
            
            content = result.get("content", [])
            if not content:
                return []
                
            text_content = content[0].get("text", "")
            if not text_content:
                return []
            
            machines_data = json.loads(text_content)
            machines = machines_data.get("machines", [])
                
            return machines
            
        except Exception:
            return []
        
    @staticmethod
    def get_job_templates():
        # get all available job templates from AWX
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL,
                "tools/call",
                {
                    "name": "lambda-awx___get_job_templates",
                    "arguments": {}
                }
            )
            
            if result.get("isError"):
                return []
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                data = json.loads(text_content)
                return data.get("templates", [])
            return []
        except Exception:
            return []

    @staticmethod
    def get_job_template_details(template_id):
        # get detailed info about a specific job template
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL,
                "tools/call",
                {
                    "name": "lambda-awx___get_job_template_details",
                    "arguments": {"template_id": template_id}
                }
            )
            
            if result.get("isError"):
                return None
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                return json.loads(text_content)
            return None
        except Exception:
            return None

    @staticmethod
    def update_job_template(template_id, update_data):
        # update a job template with new settings
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL,
                "tools/call",
                {
                    "name": "lambda-awx___update_job_template",
                    "arguments": {
                        "template_id": template_id,
                        "update_data": update_data
                    }
                }
            )
            
            if result.get("isError"):
                return None
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                return json.loads(text_content)
            return None
        except Exception:
            return None

    @staticmethod
    def get_host_id_by_ip(host_ip):
        # find the AWX host ID using its IP address
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL, 
                "tools/call",
                {
                    "name": "lambda-awx___get_host_id_by_ip",
                    "arguments": {"host_ip": host_ip}
                }
            )
            
            if result.get("isError"):
                return None
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                data = json.loads(text_content)
                return data.get("host_id")
            return None
        except Exception:
            return None

    @staticmethod
    def get_inventory_id_by_name(inventory_name):
        # find inventory ID using its name
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL,
                "tools/call",
                {
                    "name": "lambda-awx___get_inventory_id_by_name",
                    "arguments": {"inventory_name": inventory_name}
                }
            )
            
            if result.get("isError"):
                return None
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                data = json.loads(text_content)
                return data.get("inventory_id")
            return None
        except Exception:
            return None

    @staticmethod
    def create_group(name, inventory_id, description=""):
        # create a new group in AWX inventory
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL,
                "tools/call",
                {
                    "name": "lambda-awx___create_group",
                    "arguments": {
                        "name": name,
                        "inventory_id": inventory_id,
                        "description": description
                    }
                }
            )
            
            if result.get("isError"):
                return None
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                data = json.loads(text_content)
                return data.get("group_id")
            return None
        except Exception:
            return None

    @staticmethod
    def add_hosts_to_group(group_id, host_ids):
        # add multiple hosts to a group
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL,
                "tools/call",
                {
                    "name": "lambda-awx___add_hosts_to_group",
                    "arguments": {
                        "group_id": group_id,
                        "host_ids": host_ids
                    }
                }
            )
            
            if result.get("isError"):
                return False
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                data = json.loads(text_content)
                return data.get("success", False)
            return False
        except Exception:
            return False

    @staticmethod
    def delete_group(group_id):
        # remove a group from AWX
        try:
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL,
                "tools/call",
                {
                    "name": "lambda-awx___delete_group",
                    "arguments": {"group_id": group_id}
                }
            )
            
            if result.get("isError"):
                return False
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                data = json.loads(text_content)
                return data.get("success", False)
            return False
        except Exception:
            return False

    @staticmethod
    def launch_job_template(template_id, extra_vars=None, **kwargs):
        # run a job template with optional parameters
        try:
            arguments = {"template_id": template_id}
            if extra_vars:
                arguments["extra_vars"] = extra_vars
            
            for key, value in kwargs.items():
                if value is not None:
                    arguments[key] = value
            
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL,
                "tools/call",
                {
                    "name": "lambda-awx___launch_job_template",
                    "arguments": arguments
                }
            )
            
            if result.get("isError"):
                content = result.get("content", [])
                error_msg = content[0].get("text", "Unknown error") if content else "Unknown error"
                return {"status": "error", "message": error_msg}
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                return json.loads(text_content)
            return {"status": "error", "message": "No response"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @staticmethod
    def launch_and_wait_job_template(template_id, extra_vars=None, wait_timeout=300, **launch_kwargs):
        # run a job template and wait for it to complete
        try:
            arguments = {"template_id": template_id, "wait_timeout": wait_timeout}
            if extra_vars:
                arguments["extra_vars"] = extra_vars
            
            for key, value in launch_kwargs.items():
                if value is not None:
                    arguments[key] = value
            
            result = GatewayManager.call_gateway(
                AWXConfig.AWX_GATEWAY_URL,
                "tools/call",
                {
                    "name": "lambda-awx___launch_and_wait_job_template",
                    "arguments": arguments
                }
            )
            
            if result.get("isError"):
                content = result.get("content", [])
                error_msg = content[0].get("text", "Unknown error") if content else "Unknown error"
                return {"status": "error", "message": error_msg}
                
            content = result.get("content", [])
            if content:
                text_content = content[0].get("text", "{}")
                return json.loads(text_content)
            return {"status": "error", "message": "No response"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

# converting DynamoDB decimal types to regular numbers
def decimal_converter(obj):
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

# AI classifies user intent to determine if it's a machine filtering request
class IntentClassifier:
    @staticmethod
    def classify_intent(user_input):
        # use AI to figure out if user wants to filter machines
        try:
            model_id = "us.amazon.nova-lite-v1:0"
            model = BedrockModel(model_id=model_id)

            prompt = f"""
            You are an intent classifier for an AWX/Ansible operations bot. Your task is to analyze the user's request and classify its intent.

            USER REQUEST: {user_input}

            INSTRUCTIONS:
            Classify the user's intent into one of the following categories:

            - "machine_filtering": The user wants to filter machines (servers, hosts) based on some criteria (like OS, location, purpose) and then run a job on them.
            - "direct_job_execution": The user wants to directly execute a job template without machine filtering.

            Consider the following:

            - If the user mentions specific machines, servers, hosts, or criteria (like Ubuntu, Bahrain, database, web server) and implies running an operation on them, it's machine_filtering.
            - If the user directly mentions a job template by name or ID, or asks to run a job without specifying target machines, it's direct_job_execution.

            CRITICAL: Your response must be a valid JSON object only, with no other text before or after it.

            RESPONSE FORMAT:
            {{
            "intent": "machine_filtering" OR "direct_job_execution",
            "reasoning": "Brief explanation of why this intent was chosen"
            }}
            """

            agent = Agent(model=model, tools=[])
            response = agent(prompt)
            response_text = response.message['content'][0]['text']

            json_text = IntentDetector.extract_json_from_text(response_text)

            try:
                result = json.loads(json_text)
                intent = result.get("intent", "direct_job_execution")
                reasoning = result.get("reasoning", "")
                return intent, reasoning
            except json.JSONDecodeError as e:
                print(f"Error parsing intent classification: {e}")
                return "direct_job_execution", "Error parsing AI response"

        except Exception as e:
            print(f"Error in intent classification: {e}")
            return "direct_job_execution", "Error in AI call"

# AI determines the best way to query the database based on user request
class DatabaseQueryPlanner:
    @staticmethod
    def analyze_user_request(user_input):
        # using AI to figure out if we should filter by status or get all machines
        try:
            model_id = "us.amazon.nova-lite-v1:0"
            model = BedrockModel(model_id=model_id)

            prompt = f"""
            You are an expert database query planner for machine inventory systems. Your task is to analyze the user's request and determine the optimal strategy for fetching machines given the available database gateway methods.

            USER REQUEST: {user_input}

            AVAILABLE DATABASE GATEWAY METHODS:
            1. get_machines() - Retrieves ALL machines (no filtering)
            2. filter_machines(status) - Filters machines ONLY by status field

            INSTRUCTIONS:
            1. Analyze if the user's request can be satisfied by filtering ONLY by status
            2. If the user specifically mentions status-related criteria (like "running", "stopped", "active", "inactive"), use status filtering
            3. If the user mentions other criteria (like "Ubuntu", "database", "Bahrain", "web servers"), we must get ALL machines and filter in memory
            4. Be conservative - only use status filtering if the request clearly relates to machine status

            CRITICAL: Your response must be a valid JSON object only, with no other text before or after it.

            RESPONSE FORMAT:
            {{
            "query_strategy": "status_filter" OR "get_all_then_filter",
            "status_filter_value": "specific_status_value_if_applicable" OR null,
            "reasoning": "Explanation of why this strategy was chosen"
            }}
            """

            agent = Agent(model=model, tools=[])
            response = agent(prompt)
            response_text = response.message['content'][0]['text']

            json_text = IntentDetector.extract_json_from_text(response_text)

            try:
                result = json.loads(json_text)
                strategy = result.get("query_strategy", "get_all_then_filter")
                status_value = result.get("status_filter_value")
                
                return strategy, status_value
            except json.JSONDecodeError:
                return "get_all_then_filter", None

        except Exception:
            return "get_all_then_filter", None

# AI filters machines based on natural language requests
class InMemoryMachineFilter:
    @staticmethod
    def filter_machines(user_input, machines):
        # using AI to understand what machines the user wants
        try:
            model_id = "us.amazon.nova-lite-v1:0"
            model = BedrockModel(model_id=model_id)

            # convert machines list to JSON for AI to process
            json_machines = json.dumps(machines, indent=2, default=decimal_converter)           

            prompt = f"""
            You are an expert machine filtering system for AWX/Ansible operations. Your task is to analyze the user's request and filter the list of machines based on the criteria provided.

            USER REQUEST: {user_input}

            AVAILABLE MACHINES:
            {json_machines}

            INSTRUCTIONS:
            1. Carefully analyze the user's request to understand ALL filtering criteria
            2. Consider ALL relevant criteria in the machine data: purpose, os_type, country, tags, host, etc.
            3. Be PRECISE and STRICT in your matching - only include machines that match ALL specified criteria
            4. Pay special attention to the "purpose" field - if the user asks for "database servers", only include machines with purpose containing "database"
            5. If the user asks for "web servers", only include machines with purpose containing "web"
            6. If the user mentions a location like "bahrain", only include machines from that location
            7. If no machines match the criteria, return an empty list
            8. Do NOT make assumptions or include machines that don't explicitly match the criteria

            CRITICAL: Your response must be a valid JSON object only, with no other text before or after it.

            RESPONSE FORMAT:
            {{
            "matching_machine_ids": ["id1", "id2", ...],
            "reasoning": "Detailed explanation of why these machines were selected and why others were excluded"
            }}
            """

            agent = Agent(model=model, tools=[])
            response = agent(prompt)
            response_text = response.message['content'][0]['text']

            json_text = IntentDetector.extract_json_from_text(response_text)

            try:
                result = json.loads(json_text)
            except json.JSONDecodeError as e:
                if response_text.strip().isdigit():
                    machine_id = response_text.strip()
                    result = {
                        "matching_machine_ids": [machine_id],
                        "reasoning": f"Machine with ID {machine_id} matches the criteria."
                    }
                else:
                    raise e

            matching_ids = result.get("matching_machine_ids", [])

            if not isinstance(matching_ids, list):
                if isinstance(matching_ids, (str, int, float)):
                    matching_ids = [str(matching_ids)]
                else:
                    matching_ids = []

            # find the actual machines that match the IDs
            filtered_machines = []
            for m in machines:
                machine_id = m.get("matching_machine_ids")

                if machine_id is not None:
                    machine_id_str = str(machine_id)

                    for match_id in matching_ids:
                        if machine_id_str == str(match_id):
                            filtered_machines.append(m)
                            break

            return filtered_machines

        except Exception:
            return []

# AI matches user requests to the right job template
class IntentDetector:
    @staticmethod
    def match_intent_to_template(user_input):
        # figure out which job template the user wants to run
        try:
            model_id = "us.amazon.nova-lite-v1:0"
            model = BedrockModel(model_id=model_id)

            job_templates = GatewayManager.get_job_templates()

            if not job_templates:
                return None

            templates_data = []
            for template in job_templates:
                templates_data.append({
                    "id": template.get("id"),
                    "name": template.get("name"),
                    "description": template.get("description", "")
                })

            prompt = f"""
            You are an intelligent job template matching system for AWX/Ansible Tower. Your task is to analyze the user's request and determine which job template best matches their intent.
            
            USER REQUEST: {user_input}
            
            AVAILABLE JOB TEMPLATES:
            {json.dumps(templates_data, indent=2, default=decimal_converter)}
            
            ANALYSIS INSTRUCTIONS:
            1. Analyze the user's request to understand their intent
            2. Compare this intent against all available job templates
            3. Consider both the template name and description when making your decision
            4. Use semantic understanding - match concepts, not just exact words
            5. For example:
               - "memory status" should match templates related to memory
               - "ping my hosts" should match templates related to connectivity
               - "how many gb left" should match templates related to disk space or storage
               - "storage" should match templates related to disk space
               - "disk space" should match templates related to disk space
            6. Be more lenient in matching - if there's any possible connection, suggest the best match

            CRITICAL: Your response must be a valid JSON object only, with no other text before or after it.

            RESPONSE FORMAT:
            {{
            "best_match": {{
            "id": "template_id_or_null_if_no_match",
            "name": "template_name_or_null_if_no_match",
            "confidence": "high/medium/low/none",
            "reasoning": "Detailed explanation of why this template matches the user's intent"
            }}
            }}
            
            If no template matches well, set "best_match" to null and explain why.
            """

            agent = Agent(model=model, tools=[])
            response = agent(prompt)
            response_text = response.message['content'][0]['text']

            json_text = IntentDetector.extract_json_from_text(response_text)

            try:
                result = json.loads(json_text)
                best_match = result.get("best_match")

                if best_match and best_match.get("id") and best_match.get("id") != "null":
                    for template in job_templates:
                        if str(template.get("id")) == str(best_match.get("id")):
                            return template

                return None

            except json.JSONDecodeError:
                return None

        except Exception:
            return None

    @staticmethod
    def extract_json_from_text(text):
        # extract JSON from AI response even if it has extra text
        pattern = r'```json\n(.*?)\n```'
        match = re.search(pattern, text, re.DOTALL)

        if match:
            return match.group(1).strip()

        json_pattern = r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}'
        match = re.search(json_pattern, text)
        if match:
            return match.group(0)

        array_pattern = r'\[[^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*\]'
        match = re.search(array_pattern, text)
        if match:
            return match.group(0)

        return text

# AI formats job results into readable responses
class ResultAnalyzer:
    @staticmethod
    def parse_job_output_with_bedrock(job_output, template_name, user_input):
        # convert technical job output into user-friendly format
        try:
            model_id = "us.amazon.nova-lite-v1:0"
            model = BedrockModel(model_id=model_id)

            prompt = f"""
            You are an expert at parsing and summarizing technical job execution outputs. Your task is to analyze the raw output from an AWX job template execution and present it in a clear, human-readable format that directly addresses the user's original question.

            CRITICAL INSTRUCTION: You must ONLY use information that is explicitly present in the raw job output provided below. Do NOT make up, fabricate, or infer any information that is not directly stated in the output. Do not add any external knowledge or assumptions about devices, systems, or configurations.

            TEMPLATE NAME: {template_name}
            USER'S ORIGINAL REQUEST: {user_input}
            RAW JOB OUTPUT: {job_output}

            INSTRUCTIONS:
            1. Analyze ONLY the raw job output provided above
            2. Extract key information that is explicitly mentioned in the output
            3. Present the information in a clear, conversational format that directly answers the user's question
            4. If the output contains technical data (like storage information, memory usage, etc.), format it in a way that's easy to understand
            5. Include ONLY metrics, statistics, or status information that are explicitly mentioned in the output
            6. If the job failed or encountered errors, explain ONLY what is stated in the output
            7. Keep your response concise but comprehensive, focusing on what the user actually needs to know
            8. If the output is empty or doesn't contain relevant information, state that clearly

            RESPONSE FORMAT:
            Provide a well-formatted response that directly answers the user's question using ONLY the information from the job output.
            """

            agent = Agent(model=model, tools=[])
            response = agent(prompt)
            parsed_output = response.message['content'][0]['text']

            return parsed_output

        except Exception:
            return f"Raw job output:\n\n{job_output}"

    @staticmethod
    def analyze_results(awx_result, user_input, template_name):
        # format job results for the user
        if awx_result.get("status") == "error":
            return f"Failed to execute {template_name}: {awx_result.get('message', 'Unknown error')}"

        job_data = awx_result.get("data", {})
        job_status = job_data.get("status", "unknown")
        job_output = awx_result.get("job_output", "")

        result_text = f"Job '{template_name}' completed with status: {job_status}\n\n"

        if job_data.get("started"):
            result_text += f"Started: {job_data.get('started')}\n"
        if job_data.get("finished"):
            result_text += f"Finished: {job_data.get('finished')}\n"
        if job_data.get("elapsed"):
            result_text += f"Duration: {job_data.get('elapsed')} seconds\n"

        if job_output:
            result_text += "\nResults:\n"
            try:
                parsed_output = ResultAnalyzer.parse_job_output_with_bedrock(job_output, template_name, user_input)
                result_text += parsed_output
            except Exception:
                result_text += f"\n{job_output}"
        else:
            result_text += "\nNo job output available."

        return result_text

# this is the main function that processes user requests
@app.entrypoint
def strands_agent_bedrock(payload):
    try:
        user_input = payload.get("prompt", "")
        if not user_input.strip():
            return """Please provide a request related to AWX operations. I can help you with:
- Monitoring: ping AWX, list hosts, show dashboard, check jobs
- Resource Management: list inventories, show projects, get credentials
- Job Operations: launch job template, check job status, run job template
- Smart Intent Detection: ask naturally like "how much storage is there?" or "ping my device"
- Machine-Specific Operations: Run operations on specific servers based on criteria"""

        # use AI to classify user intent instead of keyword matching
        intent, reasoning = IntentClassifier.classify_intent(user_input)
        is_machine_filter_request = (intent == "machine_filtering")

        if is_machine_filter_request:
            # workflow for running jobs on specific machines
            
            # step 1: figure out how to query the database
            query_strategy, status_value = DatabaseQueryPlanner.analyze_user_request(user_input)

            # step 2: get machines from database
            if query_strategy == "status_filter" and status_value:
                machines = GatewayManager.get_machines_by_status(status_value)
            else:
                machines = GatewayManager.get_machines()

            if not machines:
                return "No machines found matching your criteria in DocumentDB."

            # step 3: apply additional filtering if needed
            if query_strategy == "status_filter":
                needs_additional_filtering = any(
                    keyword in user_input.lower() for keyword in 
                    ["ubuntu", "red hat", "web", "database", "bahrain", "usa", "production"]
                )
                
                if needs_additional_filtering:
                    machines = InMemoryMachineFilter.filter_machines(user_input, machines)
            else:
                machines = InMemoryMachineFilter.filter_machines(user_input, machines)

            if not machines:
                return "No machines match your filtering criteria."

            # step 4: find these machines in AWX
            host_ids = []
            for machine in machines:
                host_ip = machine.get("host")
                if not host_ip:
                    continue

                host_id = GatewayManager.get_host_id_by_ip(host_ip)
                if host_id:
                    host_ids.append(host_id)

            if not host_ids:
                return "No matching hosts found in AWX."

            # step 5: get inventory and match job template
            inventory_id = GatewayManager.get_inventory_id_by_name(AWXConfig.DEFAULT_INVENTORY)
            if not inventory_id:
                return f"Inventory '{AWXConfig.DEFAULT_INVENTORY}' not found."

            matched_template = IntentDetector.match_intent_to_template(user_input)
            if not matched_template:
                return "No job template found for your request."

            template_name = matched_template.get("name")
            template_id = matched_template.get("id")

            # step 6: create a temporary group for these hosts
            group_name = f"{template_name.lower().replace(' ', '_')}_group_{int(time.time())}"
            group_id = GatewayManager.create_group(
                name=group_name,
                inventory_id=inventory_id,
                description=f"Auto-generated group for {template_name} on request: {user_input[:50]}"
            )

            if not group_id:
                return "Failed to create group in AWX."

            # step 7: add hosts to the group
            success = GatewayManager.add_hosts_to_group(group_id, host_ids)
            if not success:
                return "Failed to add hosts to group."

            # step 8: run the job on the group
            template_details = GatewayManager.get_job_template_details(template_id)
            if template_details is None:
                return "Failed to get job template details"

            original_ask_limit = template_details.get("ask_limit_on_launch", False)
            need_to_revert = False

            # enable limit parameter if needed
            if not original_ask_limit:
                update_data = {"ask_limit_on_launch": True}
                updated_template = GatewayManager.update_job_template(template_id, update_data)
                if updated_template is None:
                    return "Failed to update job template to enable limit parameter"
                need_to_revert = True

            try:
                # run job with limit set to our group
                awx_result = GatewayManager.launch_and_wait_job_template(
                    template_id,
                    limit=group_name
                )

                # check if limit worked
                limit_worked = False
                if (awx_result.get("status") == "success" and
                    "ignored_fields" not in awx_result.get("data", {})):
                    limit_worked = True
                elif (awx_result.get("status") == "success" and
                      "ignored_fields" in awx_result.get("data", {}) and
                      "limit" not in awx_result["data"]["ignored_fields"]):
                    limit_worked = True

                # fallback to extra_vars if limit didn't work
                if not limit_worked:
                    extra_vars = {
                        "target_group": group_name,
                        "target_group_id": str(group_id)
                    }
                    awx_result = GatewayManager.launch_and_wait_job_template(
                        template_id,
                        extra_vars=extra_vars
                    )
            finally:
                # restore original template settings
                if need_to_revert:
                    update_data = {"ask_limit_on_launch": original_ask_limit}
                    GatewayManager.update_job_template(template_id, update_data)

            # clean up temporary group
            GatewayManager.delete_group(group_id)

            # format and return results
            response_text = ResultAnalyzer.analyze_results(awx_result, user_input, template_name)

        else:
            # simpler workflow for running jobs on all hosts
            
            # get available job templates
            job_templates = GatewayManager.get_job_templates()
            if not job_templates:
                return "No job templates found in AWX."

            # match user request to a template
            matched_template = IntentDetector.match_intent_to_template(user_input)

            if matched_template:
                template_name = matched_template.get("name")
                template_id = matched_template.get("id")

                # run the job template
                awx_result = GatewayManager.launch_and_wait_job_template(template_id)

                response_text = ResultAnalyzer.analyze_results(awx_result, user_input, template_name)

                return response_text
            else:
                return f"I couldn't find a job template that matches your request: \"{user_input}\""

        return response_text

    except Exception as e:
        import traceback
        error_msg = f"Error in AWX agent processing: {str(e)}\n{traceback.format_exc()}"
        return error_msg

if __name__ == "__main__":
    app.run()