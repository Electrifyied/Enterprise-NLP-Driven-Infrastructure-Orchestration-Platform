# Enterprise NLP-Driven Infrastructure Orchestration Platform

## Overview

This platform provides a natural language interface for managing and orchestrating large-scale enterprise infrastructure across hybrid cloud and on-premises environments. Built to address the complexity of managing hundreds of distributed devices, the system allows operators to query and execute operations on infrastructure using conversational language rather than traditional scripting or manual intervention.

The solution integrates AI-driven intent detection with enterprise automation tools to provide a unified control plane for infrastructure management, monitoring, and compliance checking.

## Problem Statement

Large enterprises face significant operational challenges when managing distributed infrastructure:

- Infrastructure spans multiple cloud providers and on-premises data centers
- Devices vary in type, purpose, and operating system
- Traditional management requires intimate knowledge of multiple automation tools
- Coordination between different teams and systems is complex
- Audit trails and compliance reporting are fragmented

This platform addresses these challenges by providing a single natural language interface that translates operator intent into concrete automation workflows.

## System Architecture

![System Architecture](docs/system-architecture.png)

The system follows a microservices architecture leveraging AWS cloud services and Kubernetes-based automation. The core workflow operates as follows:

1. **User Interface Layer**: Operators interact with the system through a conversational interface built using Streamlit
2. **Intent Processing**: The Agent Core Runtime uses Amazon Bedrock to interpret natural language requests and classify user intent
3. **Authentication & Authorization**: Amazon Cognito validates user identity and enforces access controls before any infrastructure operations
4. **Device Discovery**: A Lambda function queries DocumentDB (MongoDB-compatible) to filter and identify target devices based on attributes like location, OS type, server role, and operational status
5. **Job Orchestration**: Another Lambda function interfaces with AWX (Ansible Tower) to select appropriate playbooks and job templates
6. **Execution**: AWX executes Ansible playbooks against the filtered device inventory using stored credentials
7. **Response Formatting**: Job outputs are parsed and converted into human-readable responses using AI

The entire workflow is auditable through AWX's native logging and job history capabilities.

For detailed visual representations of the system workflow, see:
- **Sequence Diagram** : Shows the complete interaction flow between all components, including authentication, database queries, job execution, and result formatting

![Sequence Diagram](docs/sequence-diagram.png)

- **Activity Diagram** : Illustrates the decision logic, conditional branching, and process flow for both machine filtering and direct execution workflows

![Activity Diagram](docs/activity-diagram.png)

Refer to `docs/DIAGRAMS.md` for instructions on rendering these PlantUML diagrams.

### Key Components

#### Agent Core Runtime
The orchestration brain of the system. This component:
- Processes natural language input using Bedrock's foundation models
- Implements intent classification to determine whether requests involve device filtering or direct job execution
- Manages database query planning to optimize device discovery
- Coordinates communication between all downstream services
- Transforms technical job outputs into conversational responses

#### Lambda Functions
Two serverless functions handle integration with external services:

**AWX Handler** (`src/lambda_functions/awx_handler.py`)
- Manages all interactions with the AWX API
- Handles job template retrieval, configuration, and execution
- Supports dynamic inventory group creation for targeted operations
- Implements job status polling and output collection
- Caches frequently accessed data to reduce API overhead

**Database Handler** (`src/lambda_functions/db_handler.py`)
- Interfaces with DocumentDB for device inventory management
- Executes queries to retrieve and filter device records
- Converts DynamoDB Decimal types for JSON serialization
- Supports both JSON-RPC and direct invocation patterns

#### Device Inventory
DocumentDB stores comprehensive metadata for all managed devices:
- Hostname and IP addressing
- Operating system and version
- Server role (web, database, application, etc.)
- Geographic location
- Operational status
- Custom attributes and tags

This schema enables flexible querying based on any combination of attributes.

#### AWX Automation Platform
AWX is deployed on Kubernetes and serves as the execution engine:
- Stores credentials for all managed devices securely
- Maintains inventory of all infrastructure
- Provides job templates for common operations
- Enforces role-based access control
- Maintains comprehensive audit logs of all automation activities

### Technology Stack

**Cloud Services**
- AWS Lambda (serverless compute)
- Amazon AgentCore (Agentic AI)
- Amazon Bedrock (LLM integration)
- Amazon Cognito (authentication)
- Amazon API Gateway (service integration)
- DocumentDB (device inventory)

**Automation & Infrastructure**
- AWX/Ansible Tower (deployed on Kubernetes)
- Ansible playbooks for device operations
- Kubernetes (AWX deployment platform)

**Development**
- Python 3.x
- Streamlit (user interface)
- Strands framework (agent development)
- urllib3 (HTTP client)
- Boto3 (AWS SDK)

## Directory Structure

```
.
├── README.md                          # This file
├── .gitignore                         # Git ignore patterns
├── .env.example                       # Environment variable template
├── src/
│   ├── agent_core_runtime.py         # Main orchestration logic
│   └── lambda_functions/
│       ├── awx_handler.py            # AWX integration Lambda
│       └── db_handler.py             # DocumentDB integration Lambda
├── playbooks/
│   ├── connectivity/
│   │   └── ping.yaml                 # Network connectivity checks
│   ├── system_checks/
│   │   ├── cpu_check.yaml            # CPU utilization monitoring
│   │   ├── memory_check.yaml         # Memory usage monitoring
│   │   └── storage_check.yaml        # Disk space monitoring
│   └── utilities/
│       └── get_hostname.yaml         # Hostname retrieval
├── schemas/
│   ├── openapi_awx.json              # AWX Lambda API schema
│   └── openapi_db.json               # Database Lambda API schema
└── docs/
    ├── project_description.txt       # Original project specification draft
    ├── system-architecture.png       # System architecture diagram
    ├── sequence-diagram.png          # Sequence diagram
    ├── activity-diagram.png          # Activity diagram
    └── DIAGRAMS.md                   # Diagram documentation
```

## Prerequisites

**AWS Account Requirements**
- API Gateway configured with JSON-RPC support
- Cognito User Pool with OAuth2 client credentials flow
- DocumentDB cluster or DynamoDB table for device inventory
- Lambda execution roles with appropriate permissions
- Bedrock access enabled in your region

**Infrastructure Requirements**
- Kubernetes cluster for AWX deployment
- AWX/Ansible Tower instance with API access
- Managed devices must be reachable from AWX
- SSH keys or credentials configured in AWX

**Development Environment**
- Python 3.9 or higher
- pip and virtualenv
- AWS CLI configured with appropriate credentials

## Installation and Configuration

### 1. Clone the Repository

```bash
git clone <repository-url>
cd enterprise-nlp-automation-platform
```

### 2. Configure Environment Variables

Copy the example environment file and populate with your values:

```bash
cp .env.example .env
```

Edit `.env` with your specific configuration:
- API Gateway URLs for AWX and database services
- Cognito authentication credentials
- AWX instance URL and API token
- DocumentDB/DynamoDB table name

### 3. Deploy Lambda Functions

**AWX Handler**
```bash
cd src/lambda_functions
zip -r awx_handler.zip awx_handler.py
aws lambda create-function \
  --function-name awx-integration \
  --runtime python3.9 \
  --handler awx_handler.lambda_handler \
  --zip-file fileb://awx_handler.zip \
  --role <lambda-execution-role-arn>
```

**Database Handler**
```bash
zip -r db_handler.zip db_handler.py
aws lambda create-function \
  --function-name db-integration \
  --runtime python3.9 \
  --handler db_handler.lambda_handler \
  --zip-file fileb://db_handler.zip \
  --role <lambda-execution-role-arn>
```

### 4. Configure API Gateway

Set up API Gateway to route requests to your Lambda functions using JSON-RPC 2.0 protocol. Update the gateway URLs in your `.env` file.

### 5. Load Ansible Playbooks into AWX

Import the playbooks from the `playbooks/` directory into your AWX instance and create corresponding job templates.

### 6. Populate Device Inventory

Load your device inventory into DocumentDB with the required schema (host, purpose, os_type, country, status, tags).

### 7. Run the Agent Core Runtime

```bash
cd src
python agent_core_runtime.py
```

## Usage Examples

The platform interprets natural language requests and translates them into infrastructure operations:

**System Monitoring**
- "Check memory usage on all database servers"
- "Show storage capacity for Ubuntu machines in Bahrain"
- "Ping all web servers"

**Filtered Operations**
- "Check CPU on Red Hat servers in the US"
- "Get storage status for production database servers"
- "Run memory check on all active web servers"

**Direct Job Execution**
- "Run the storage check job template"
- "Execute ping playbook"

The system automatically:
1. Classifies the intent
2. Filters the device inventory based on criteria
3. Creates temporary host groups in AWX if needed
4. Selects the appropriate job template
5. Executes the operation
6. Returns results in natural language

## Security Considerations

**Authentication**
- All API calls are authenticated through Cognito
- Bearer tokens are cached with automatic expiration handling
- Token refresh occurs before expiration to prevent service interruption

**Secrets Management**
- Device credentials are stored exclusively in AWX credential vault
- Environment variables contain only non-sensitive configuration
- API tokens should be rotated regularly
- Lambda functions use IAM roles, not hardcoded credentials

**Network Security**
- SSL verification can be enforced for all AWX communication
- API Gateway provides a security boundary between user requests and backend services
- DocumentDB is isolated within VPC

**Audit Trail**
- All automation jobs are logged in AWX
- Job history includes timestamp, user, target devices, and outcomes
- Failed operations are logged with error details

## Operational Notes

**Caching Strategy**
The system implements caching at multiple levels to reduce latency:
- Cognito tokens are cached until near expiration
- AWX job templates are cached for 10 minutes
- Host inventory is cached for 10 minutes

**Dynamic Group Management**
For operations targeting specific devices, the system creates temporary groups in AWX, executes the job against that group, then removes the group to prevent inventory clutter.

**Error Handling**
Each component implements graceful degradation:
- Lambda functions return structured error responses
- Intent classification falls back to direct execution on failure
- Job output parsing falls back to raw output if AI parsing fails

## Limitations and Future Enhancements

**Current Limitations**
- Streamlit interface is not included in this repository
- Default inventory must be configured manually in the code
- Single-region deployment only

**Planned Enhancements**
- Multi-region support for global infrastructure
- Advanced scheduling for batch operations
- Integration with ticketing systems for change management
- Real-time streaming of job outputs
- Enhanced analytics and reporting dashboard

## Contributing

This project follows standard software engineering practices. When contributing:
- Maintain the existing code structure
- Add unit tests for new functionality
- Update documentation for any API changes
- Follow PEP 8 style guidelines for Python code

## License

Internal enterprise use only.

## Support

For questions or issues, contact me.