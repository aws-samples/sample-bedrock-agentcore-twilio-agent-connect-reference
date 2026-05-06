# Third-Party Licenses

This project uses the following third-party dependencies:

## Python Dependencies

| Dependency | License | Source |
|-----------|---------|--------|
| `strands-agents` | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) | [github.com/strands-agents/sdk-python](https://github.com/strands-agents/sdk-python) |
| `bedrock-agentcore` | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) | [PyPI](https://pypi.org/project/bedrock-agentcore/) |
| `boto3` | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) | [PyPI](https://pypi.org/project/boto3/) |
| `fastapi` | [MIT](https://opensource.org/licenses/MIT) | [PyPI](https://pypi.org/project/fastapi/) |
| `uvicorn` | [BSD-3-Clause](https://opensource.org/licenses/BSD-3-Clause) | [PyPI](https://pypi.org/project/uvicorn/) |
| `websockets` | [BSD-3-Clause](https://opensource.org/licenses/BSD-3-Clause) | [PyPI](https://pypi.org/project/websockets/) |
| `httpx` | [BSD-3-Clause](https://opensource.org/licenses/BSD-3-Clause) | [PyPI](https://pypi.org/project/httpx/) |
| `pydantic` | [MIT](https://opensource.org/licenses/MIT) | [PyPI](https://pypi.org/project/pydantic/) |
| `twilio-agent-connect-aws` | [MIT](https://opensource.org/licenses/MIT) | [PyPI](https://pypi.org/project/twilio-agent-connect-aws/) |
| `twilio-agent-connect` | [MIT](https://opensource.org/licenses/MIT) | [PyPI](https://pypi.org/project/twilio-agent-connect/) |

## Node.js Dependencies (CDK Infrastructure)

| Dependency | License | Source |
|-----------|---------|--------|
| `aws-cdk-lib` | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) | [npm](https://www.npmjs.com/package/aws-cdk-lib) |
| `constructs` | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) | [npm](https://www.npmjs.com/package/constructs) |
| `@aws/agentcore-cdk` | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) | [npm](https://www.npmjs.com/package/@aws/agentcore-cdk) |

## License Texts

- **Apache License 2.0**: https://www.apache.org/licenses/LICENSE-2.0
- **MIT License**: https://opensource.org/licenses/MIT
- **BSD 3-Clause License**: https://opensource.org/licenses/BSD-3-Clause

For the complete list of transitive dependencies and their versions, see `uv.lock` (Python) and `infra/platform/package-lock.json` (Node.js).
