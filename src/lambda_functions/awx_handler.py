import json
import os
import urllib3
import time
from datetime import datetime, timedelta

# setting up configuration for AWX
AWX_URL = os.getenv("AWX_URL") #URL of the AWX
AWX_TOKEN = os.getenv("AWX_TOKEN") # write token of AWX
AWX_VERIFY_SSL = os.getenv("AWX_VERIFY_SSL", "false").lower() == "true"

# setting up HTTP client (with or without SSL verification)
if AWX_VERIFY_SSL:
    http = urllib3.PoolManager()
else:
    http = urllib3.PoolManager(cert_reqs='CERT_NONE')
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# storing data temporarily to avoid repeated API calls
class CacheManager:
    templates_cache = {"templates": None, "expires_at": None}
    inventory_cache = {"inventory": None, "expires_at": None}
    hosts_cache = {"hosts": None, "expires_at": None}

def lambda_handler(event, context):
    # main function that AWS Lambda calls
    try:
        tool_name = None
        arguments = {}
        
        # figure out what function to call based on the event structure
        if 'host_ip' in event:
            tool_name = 'get_host_id_by_ip'
            arguments = {'host_ip': event['host_ip']}
        elif 'template_id' in event and 'update_data' in event:
            tool_name = 'update_job_template'
            arguments = {'template_id': event['template_id'], 'update_data': event['update_data']}
        elif 'template_id' in event and ('extra_vars' in event or 'limit' in event or 'wait_timeout' in event):
            if 'wait_timeout' in event:
                tool_name = 'launch_and_wait_job_template'
            else:
                tool_name = 'launch_job_template'
            arguments = {k: v for k, v in event.items()}
        elif 'template_id' in event:
            tool_name = 'get_job_template_details'
            arguments = {'template_id': event['template_id']}
        elif 'job_id' in event:
            if 'timeout' in event or 'poll_interval' in event:
                tool_name = 'wait_for_job_completion'
            else:
                tool_name = 'get_job_status'
            arguments = {k: v for k, v in event.items()}
        elif 'inventory_name' in event:
            tool_name = 'get_inventory_id_by_name'
            arguments = {'inventory_name': event['inventory_name']}
        elif 'group_id' in event and 'host_ids' in event:
            tool_name = 'add_hosts_to_group'
            arguments = {'group_id': event['group_id'], 'host_ids': event['host_ids']}
        elif 'group_id' in event:
            tool_name = 'delete_group'
            arguments = {'group_id': event['group_id']}
        elif 'name' in event and 'inventory_id' in event:
            tool_name = 'create_group'
            arguments = {k: v for k, v in event.items()}
        elif event.get('action') == 'get_job_templates' or (not event or len(event.keys()) == 0):
            tool_name = 'get_job_templates'
            arguments = {}
        elif 'tool' in event:
            tool_name = event['tool'].replace('lambda-awx___', '')
            arguments = event.get('arguments', {})
        elif 'action' in event:
            tool_name = event['action']
            arguments = event
        
        if not tool_name:
            return {"error": "No tool name could be determined from the event"}
        
        # call the appropriate function based on tool_name
        if tool_name == "get_job_templates":
            return get_job_templates()
        elif tool_name == "get_job_template_details":
            template_id = arguments.get("template_id")
            return get_job_template_details(template_id)
        elif tool_name == "update_job_template":
            template_id = arguments.get("template_id")
            update_data = arguments.get("update_data")
            return update_job_template(template_id, update_data)
        elif tool_name == "get_host_id_by_ip":
            host_ip = arguments.get("host_ip")
            return {"host_id": get_host_id_by_ip(host_ip)}
        elif tool_name == "get_inventory_id_by_name":
            inventory_name = arguments.get("inventory_name")
            return {"inventory_id": get_inventory_id_by_name(inventory_name)}
        elif tool_name == "create_group":
            name = arguments.get("name")
            inventory_id = arguments.get("inventory_id")
            description = arguments.get("description", "")
            return {"group_id": create_group(name, inventory_id, description)}
        elif tool_name == "add_hosts_to_group":
            group_id = arguments.get("group_id")
            host_ids = arguments.get("host_ids")
            return {"success": add_hosts_to_group(group_id, host_ids)}
        elif tool_name == "delete_group":
            group_id = arguments.get("group_id")
            return {"success": delete_group(group_id)}
        elif tool_name == "launch_job_template":
            template_id = arguments.get("template_id")
            extra_vars = arguments.get("extra_vars")
            limit = arguments.get("limit")
            return launch_job_template(template_id, extra_vars, limit=limit)
        elif tool_name == "get_job_status":
            job_id = arguments.get("job_id")
            return get_job_status(job_id)
        elif tool_name == "get_job_output":
            job_id = arguments.get("job_id")
            return {"output": get_job_output(job_id)}
        elif tool_name == "wait_for_job_completion":
            job_id = arguments.get("job_id")
            timeout = arguments.get("timeout", 300)
            poll_interval = arguments.get("poll_interval", 5)
            return wait_for_job_completion(job_id, timeout, poll_interval)
        elif tool_name == "launch_and_wait_job_template":
            template_id = arguments.get("template_id")
            extra_vars = arguments.get("extra_vars")
            limit = arguments.get("limit")
            wait_timeout = arguments.get("wait_timeout", 300)
            return launch_and_wait_job_template(template_id, extra_vars, wait_timeout, limit=limit)
        else:
            return {"error": f"Unknown tool: {tool_name}"}
            
    except Exception as e:
        import traceback
        return {"error": str(e), "traceback": traceback.format_exc()}

def get_awx_headers():
    # prepare headers for AWX API calls with authentication
    return {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {AWX_TOKEN}"
    }

def make_request(method, url, headers=None, body=None, timeout=30):
    # make HTTP requests to AWX API
    try:
        if body:
            encoded_body = json.dumps(body).encode('utf-8')
        else:
            encoded_body = None
            
        response = http.request(
            method,
            url,
            body=encoded_body,
            headers=headers,
            timeout=timeout
        )
        
        return response
    except Exception as e:
        raise

def get_job_templates():
    # get list of all job templates from AWX
    # check if we have cached templates first
    if (CacheManager.templates_cache["templates"] and
        CacheManager.templates_cache["expires_at"] > datetime.utcnow()):
        return {"templates": CacheManager.templates_cache["templates"]}

    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/job_templates/"

    try:
        response = make_request('GET', url, headers=headers)
        
        if response.status != 200:
            return {"templates": []}

        data = json.loads(response.data.decode('utf-8'))
        templates = data.get("results", [])

        # save templates to cache for 10 minutes
        CacheManager.templates_cache["templates"] = templates
        CacheManager.templates_cache["expires_at"] = datetime.utcnow() + timedelta(minutes=10)

        return {"templates": templates}
    except Exception:
        return {"templates": []}

def get_job_template_details(template_id):
    # get detailed info about a specific job template
    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/job_templates/{template_id}/"

    try:
        response = make_request('GET', url, headers=headers)
        
        if response.status != 200:
            return None
            
        return json.loads(response.data.decode('utf-8'))
    except Exception:
        return None

def update_job_template(template_id, update_data):
    # update a job template with new settings
    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/job_templates/{template_id}/"

    try:
        response = make_request('PATCH', url, headers=headers, body=update_data)
        
        if response.status not in [200, 201]:
            return None
            
        return json.loads(response.data.decode('utf-8'))
    except Exception:
        return None

def get_all_hosts():
    # get list of all hosts from AWX
    # check cache first
    if (CacheManager.hosts_cache["hosts"] and
        CacheManager.hosts_cache["expires_at"] > datetime.utcnow()):
        return CacheManager.hosts_cache["hosts"]

    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/hosts/"

    try:
        response = make_request('GET', url, headers=headers)
        
        if response.status != 200:
            return []

        data = json.loads(response.data.decode('utf-8'))
        hosts = data.get("results", [])

        # cache hosts for 10 minutes
        CacheManager.hosts_cache["hosts"] = hosts
        CacheManager.hosts_cache["expires_at"] = datetime.utcnow() + timedelta(minutes=10)

        return hosts
    except Exception:
        return []

def get_host_id_by_ip(host_ip):
    # find a host in AWX by its IP address
    hosts = get_all_hosts()

    for host in hosts:
        if not isinstance(host, dict):
            continue

        host_name = host.get("name")
        host_variables = host.get("variables", {})

        if not isinstance(host_variables, dict):
            host_variables = {}

        ansible_host = host_variables.get("ansible_host")

        # check if either the hostname or ansible_host matches the IP
        if host_name == host_ip or ansible_host == host_ip:
            return host.get("id")

    return None

def get_inventory_id_by_name(inventory_name):
    # find an inventory by its name
    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/inventories/?name={inventory_name}"

    try:
        response = make_request('GET', url, headers=headers)
        
        if response.status != 200:
            return None

        data = json.loads(response.data.decode('utf-8'))
        results = data.get("results", [])

        if results:
            return results[0].get("id")

        return None
    except Exception:
        return None

def create_group(name, inventory_id, description=""):
    # create a new group in an AWX inventory
    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/groups/"

    payload = {
        "name": name,
        "description": description,
        "inventory": inventory_id
    }

    try:
        response = make_request('POST', url, headers=headers, body=payload)
        
        if response.status not in [200, 201]:
            return None

        result = json.loads(response.data.decode('utf-8'))
        return result.get("id")
    except Exception:
        return None
        
def add_hosts_to_group(group_id, host_ids):
    # add multiple hosts to a group
    headers = get_awx_headers()

    success = True
    for host_id in host_ids:
        url = f"{AWX_URL}/api/v2/groups/{group_id}/hosts/"
        payload = {"id": host_id}

        try:
            response = make_request('POST', url, headers=headers, body=payload)

            if response.status not in [200, 201, 204, 400]:
                success = False

        except Exception:
            success = False

    return success

def delete_group(group_id):
    # remove a group from AWX
    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/groups/{group_id}/"

    try:
        response = make_request('DELETE', url, headers=headers)
        
        if response.status == 204:
            return True
        else:
            return False
    except Exception:
        return False

def launch_job_template(template_id, extra_vars=None, **kwargs):
    # run a job template with optional parameters
    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/job_templates/{template_id}/launch/"

    payload = {}
    if extra_vars:
        if isinstance(extra_vars, dict):
            payload["extra_vars"] = json.dumps(extra_vars)
        else:
            payload["extra_vars"] = extra_vars

    # add any additional parameters
    for key, value in kwargs.items():
        if value is not None:
            payload[key] = value

    try:
        response = make_request('POST', url, headers=headers, body=payload)
        
        if response.status not in [200, 201]:
            return {"status": "error", "message": f"HTTP {response.status}"}

        result = json.loads(response.data.decode('utf-8'))

        return {
            "status": "success",
            "data": result
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}

def get_job_status(job_id):
    # check the current status of a running job
    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/jobs/{job_id}/"

    try:
        response = make_request('GET', url, headers=headers)
        
        if response.status != 200:
            return {"status": "error", "message": f"HTTP {response.status}"}

        result = json.loads(response.data.decode('utf-8'))
        return {
            "status": "success",
            "data": result
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}

def get_job_output(job_id):
    # get the console output from a job
    headers = get_awx_headers()
    url = f"{AWX_URL}/api/v2/jobs/{job_id}/stdout/"

    try:
        response = make_request('GET', url, headers=headers)

        if response.status == 200:
            return response.data.decode('utf-8')
        elif response.status == 202:
            return "Output is being generated, please try again later."
        elif response.status == 204:
            return "No output available for this job."
        else:
            return f"Error retrieving output: {response.status}"
    except Exception as e:
        return f"Error getting job output: {str(e)}"

def wait_for_job_completion(job_id, timeout=300, poll_interval=5):
    # wait for a job to finish and return the results
    start_time = time.time()

    while time.time() - start_time < timeout:
        result = get_job_status(job_id)

        if result["status"] != "success":
            return result

        job_data = result["data"]
        status = job_data.get("status", "unknown")

        # check if job is done
        if status in ["successful", "failed", "error", "canceled"]:
            job_output = get_job_output(job_id)
            return {
                "status": "success",
                "data": job_data,
                "job_output": job_output
            }

        # wait before checking again
        time.sleep(poll_interval)

    return {
        "status": "timeout",
        "message": f"Job {job_id} did not complete within {timeout} seconds"
    }

def launch_and_wait_job_template(template_id, extra_vars=None, wait_timeout=300, **launch_kwargs):
    # run a job template and wait for it to complete
    launch_result = launch_job_template(template_id, extra_vars, **launch_kwargs)

    if launch_result["status"] != "success":
        return launch_result

    job_data = launch_result["data"]
    job_id = job_data.get("id")

    if not job_id:
        return {"status": "error", "message": "No job ID returned from launch"}

    # wait for the job to finish
    completion_result = wait_for_job_completion(job_id, wait_timeout)

    return completion_result