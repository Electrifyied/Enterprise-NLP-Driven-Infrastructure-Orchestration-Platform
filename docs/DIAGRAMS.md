# System Diagrams

This directory contains diagrams documenting the system architecture and workflows.

## Available Diagrams

### 1. Sequence Diagram
![Sequence Diagram](docs/sequence-diagram.png)

The sequence diagram illustrates the complete interaction flow between all system components for a typical machine filtering operation. It shows:

- User request flow through the Streamlit interface
- Authentication via Amazon Cognito with token caching
- Intent classification using Amazon Bedrock
- Database query planning and execution through DocumentDB
- Dynamic group creation in AWX
- Job template matching using AI
- Job execution and polling workflow
- Result parsing and formatting
- Cleanup operations

This diagram is particularly useful for:
- Understanding the order of operations
- Identifying all integration points between services
- Debugging issues in the workflow
- Explaining the system to new team members

### 2. Activity Diagram
![Activity Diagram](docs/activity-diagram.png)

The activity diagram shows the decision logic and process flow for the entire orchestration platform. It includes:

- Conditional branching based on intent classification
- Database query strategy selection
- Machine filtering logic with multiple decision points
- Dynamic group creation workflow
- Job template selection and matching
- Error handling paths
- Cleanup and audit trail processes

This diagram is particularly useful for:
- Understanding business logic and decision points
- Identifying potential failure scenarios
- Planning error handling strategies
- Documenting operational workflows

## Additional Documentation

For more details on the system architecture, see:
- `README.md` - Complete system documentation
- `project_description.txt` - Original project specification
- `system-architecture.png` - High-level architecture diagram

## Questions or Issues

If you have questions about the diagrams or notice any inaccuracies, please contact me or open an issue in the repository.