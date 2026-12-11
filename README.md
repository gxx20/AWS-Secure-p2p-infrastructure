# Secure P2P Infrastructure on AWS

Cloud Engineering · Network Infrastructure · Security · Terraform

## Overview

This project explores how a peer-to-peer file-sharing application
can be deployed and operated in a cloud environment without exposing
its central directory to the public Internet.

It builds on an existing Python TCP/IP application by moving the
directory service to AWS, while preserving direct communication
between peers. Terraform manages the infrastructure, AWS Systems
Manager provides remote access, and CloudWatch monitors service
availability.

The project was carried out alongside my second year of a Master's
degree in Computer Science, specialising in Network and Systems
Engineering (IRS) at Université Paris-Saclay.

The focus is on infrastructure deployment, network security,
automation and operational monitoring rather than application
development alone.

## Architecture

The architecture separates directory operations from file transfers.
The EC2 instance handles authentication, file registration and
discovery, while peers exchange files directly.

Access to the directory is established through an SSM port-forwarding
session. No inbound ports are opened on the EC2 instance.

```mermaid
flowchart TB
    subgraph Local["Local Environment"]
        Alice["Peer Alice"]
        Bob["Peer Bob"]
        Tunnel["SSM Port Forwarding"]
        Alice --> Tunnel
        Bob --> Tunnel
        Alice <-->|Direct P2P transfer| Bob
    end

    subgraph AWS["AWS - Paris Region"]
        SSM["AWS Systems Manager"]

        subgraph VPC["VPC - 10.0.0.0/16"]
            subgraph Subnet["Public Subnet - 10.0.1.0/24"]
                EC2["EC2 - Amazon Linux 2023"]
                Directory["Python TLS Directory"]
                Health["Health Check - systemd timer"]
                EC2 --- Directory
                Health --> Directory
            end
        end

        IAM["IAM Instance Role"]
        CW["Amazon CloudWatch"]
        SNS["Amazon SNS"]

        SSM --- EC2
        IAM --- EC2
        Health -->|Custom metric| CW
        CW --> SNS
    end

    Tunnel <-->|TLS through SSM| SSM
    SNS --> Email["Email Notifications"]
```

## Technology Stack

| Area | Technologies |
|---|---|
| Cloud infrastructure | AWS EC2, VPC, IAM |
| Infrastructure as Code | Terraform |
| Operating system | Amazon Linux 2023 |
| Networking | TCP/IP, VPC, Security Groups |
| Remote access | AWS Systems Manager |
| Application | Python, JSON, SQLite |
| Security | TLS 1.3, PBKDF2, IMDSv2 |
| File integrity | SHA-256 |
| System automation | cloud-init, systemd |
| Monitoring and alerting | CloudWatch, SNS |
| Continuous integration | GitHub Actions |
| Version control | Git, GitHub |

## Infrastructure Design

Terraform provisions the infrastructure in the AWS Europe (Paris)
region, eu-west-3.

The environment consists of a dedicated VPC, a public subnet,
an Internet Gateway and a t3.micro EC2 instance running Amazon
Linux 2023.

Although the instance is located in a public subnet, its Security
Group does not allow inbound traffic. Administrative access and
application connectivity rely on AWS Systems Manager instead of
a publicly accessible SSH service.

The deployment includes:

- A dedicated VPC and subnet.
- An Internet Gateway and associated routing.
- An EC2 instance with an encrypted gp3 EBS volume.
- A Security Group without inbound rules.
- An IAM instance role and instance profile.
- A CloudWatch alarm.
- An SNS topic and email subscription.

The initial Terraform deployment created 14 managed resources.

Application installation and service configuration are automated
through cloud-init. The directory runs as a systemd service under
a dedicated Linux user rather than the root account.

## Security

Security considerations guided several infrastructure decisions.

### Access Management

Administrative access relies on an IAM identity protected by MFA
and temporary AWS CLI authentication. The EC2 instance uses an
IAM role instead of locally stored AWS access keys.

AWS Systems Manager provides remote shell access and port
forwarding without opening SSH or application ports.

### Network Security

The directory listens exclusively on 127.0.0.1:5000.

Clients access it through an SSM tunnel, with TLS protecting
application-level communication. During testing, the connection
successfully negotiated TLS 1.3 and certificate verification passed.

Direct file transfers between peers remain unencrypted in the
current implementation. The demonstration therefore takes place
in a controlled, trusted environment.

### Authentication and Data Protection

User accounts are stored in SQLite, with passwords protected
through PBKDF2 hashing.

The EC2 instance uses encrypted EBS storage and requires IMDSv2
for instance metadata access.

Downloaded files are checked against SHA-256 hashes to verify
their integrity. Private keys, Terraform state files and personal
configuration files are excluded from version control.

## Peer-to-Peer Communication

The central directory maintains information about users and
available files. It does not relay file contents.

Alice publishes a catalogue of shared files to the directory.
Bob authenticates, searches the catalogue and retrieves the
information needed to establish a direct connection with Alice.

Once the transfer is complete, Bob verifies the file's integrity
and can make it available for subsequent transfers.

```mermaid
sequenceDiagram
    participant A as Alice
    participant D as AWS P2P Directory
    participant B as Bob

    A->>D: TLS authentication
    A->>D: Publish file catalogue
    B->>D: TLS authentication
    B->>D: Search files
    D-->>B: File and peer information
    B->>A: Request file
    A-->>B: Direct file transfer
    B->>B: SHA-256 integrity verification
```

## Deployment

### Prerequisites

Before deploying the infrastructure, install:

- Python 3
- Terraform
- AWS CLI
- AWS Session Manager Plugin
- OpenSSL

An AWS account with the appropriate IAM permissions is required.
Configure a budget alert before creating cloud resources.

### 1. Configure Terraform

From the project root:

```bash
cd infra
cp terraform.tfvars.example terraform.tfvars
```

Edit terraform.tfvars with your email address and preferred
AWS region.

The default configuration uses eu-west-3.

Do not commit this file to Git.

### 2. Provision the Infrastructure

```bash
terraform init
terraform fmt -check
terraform validate
terraform plan
terraform apply
```

Review the execution plan before confirming deployment.

### 3. Connect to EC2

Retrieve the instance ID from the Terraform outputs:

```bash
ID=$(terraform output -raw instance_id)
```

Open a remote session:

```bash
aws ssm start-session \
  --target "$ID" \
  --region eu-west-3
```

Check that the directory is running:

```bash
sudo systemctl status p2p-directory
```

Retrieve the public certificate:

```bash
sudo cat /var/lib/p2p/certs/central.crt
```

Copy the complete public certificate into a local file named
central-aws.crt at the project root.

Never copy or expose the corresponding private key.

Confirm the SNS subscription using the confirmation email
sent to the configured address.

### 4. Establish the SSM Tunnel

From the infra directory, open a separate terminal:

```bash
ID=$(terraform output -raw instance_id)

aws ssm start-session \
  --target "$ID" \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["5000"],"localPortNumber":["5000"]}' \
  --region eu-west-3
```

Keep this session open while running the P2P clients.

### 5. Verify the TLS Connection

From the project root:

```bash
openssl s_client \
  -connect 127.0.0.1:5000 \
  -CAfile central-aws.crt \
  -verify_ip 127.0.0.1 \
  -verify_return_error \
  </dev/null
```

A successful certificate verification should return:

```text
Verify return code: 0 (ok)
```

### 6. Prepare the Demonstration

Create two local directories representing Alice and Bob:

```bash
mkdir -p demo/alice demo/bob

printf 'IP Routing Course\n' > demo/alice/course.txt
printf '{"course.txt":"IP Routing"}\n' > demo/alice/catalogue.json
```

The catalogue.json file identifies which files Alice makes
available to other peers.

### 7. Start Alice

```bash
python3 pair.py \
  --central 127.0.0.1 \
  --port-central 5000 \
  --utilisateur alice \
  --inscrire \
  --port 5001 \
  --dossier demo/alice \
  --cert central-aws.crt \
  --ecoute 127.0.0.1 \
  --adresse-annoncee 127.0.0.1
```

### 8. Start Bob

In another terminal:

```bash
python3 pair.py \
  --central 127.0.0.1 \
  --port-central 5000 \
  --utilisateur bob \
  --inscrire \
  --port 5002 \
  --dossier demo/bob \
  --cert central-aws.crt \
  --ecoute 127.0.0.1 \
  --adresse-annoncee 127.0.0.1
```

The --inscrire option is only required when creating an account.
Remove it when reconnecting with an existing account.

### 9. Publish and Download a File

In Alice's interactive session:

```text
actualiser
```

In Bob's session:

```text
chercher routing
```

Check that course.txt appears in the results, then select its
corresponding number.

For example:

```text
prendre 1
```

### 10. Verify File Integrity

```bash
shasum -a 256 demo/alice/course.txt demo/bob/course.txt
```

Matching hashes confirm that the downloaded file has the same
content as the original.

## Monitoring and Alerting

Infrastructure availability alone does not guarantee that an
application is operational. An EC2 instance can remain running
while its directory service is unavailable.

To address this distinction, a Python health check monitors
the directory service every minute through a systemd timer.

The result is published as a custom CloudWatch metric.

| Parameter | Value |
|---|---|
| Namespace | IRS/P2P |
| Metric | DirectoryHealthy |
| Healthy state | 1 |
| Unhealthy state | 0 |
| Period | 60 seconds |
| Statistic | Minimum |
| Evaluation periods | 2 |
| Datapoints to alarm | 2 |
| Threshold | Below 1 |
| Missing data | Breaching |

Two unhealthy evaluation periods are required to trigger the
alarm. This configuration reduces unnecessary notifications
caused by short interruptions.

When the alarm changes state, CloudWatch publishes a notification
to Amazon SNS, which delivers an email to the subscribed address.

```mermaid
flowchart LR
    A["P2P Directory"] --> B["Python Health Check"]
    B --> C["CloudWatch Metric"]
    C --> D["CloudWatch Alarm"]
    D --> E["Amazon SNS"]
    E --> F["Email Notification"]
```

Notifications are configured for both failure detection and
service recovery.

## Experimental Evaluation

The infrastructure was deployed and tested on December 11, 2026.

The experiments covered infrastructure provisioning, remote
connectivity, authentication, file transfers and application
monitoring.

### Functional Results

| Test | Result |
|---|---|
| Terraform deployment | 14 resources created |
| Python unit tests | 8 out of 8 passed |
| EC2 remote access through SSM | Successful |
| TLS certificate verification | Successful |
| Negotiated TLS version | TLS 1.3 |
| Peer authentication | Successful |
| File catalogue publication | Successful |
| File discovery | Successful |
| Direct P2P transfer | Successful |
| SHA-256 integrity verification | Matching hashes |
| Application failure detection | Successful |
| Service recovery detection | Successful |
| SNS failure notification | Received |
| SNS recovery notification | Received |

The file-transfer experiment was conducted using two independent
Python processes on the same Mac. The directory service was hosted
remotely on AWS.

A 34-byte test file was successfully transferred from Alice to Bob.
The SHA-256 hashes of the original and downloaded files were identical.

### Failure Simulation

Three controlled interruptions were introduced by stopping the
directory service while keeping the EC2 instance and its
monitoring timer running.

The first interruption generated a single unhealthy datapoint.
The CloudWatch alarm remained in the OK state, as expected
from its evaluation configuration.

The second interruption lasted long enough to trigger the alarm.
Systemd logs and CloudWatch state transitions were collected
to measure the detection and recovery delays.

A third interruption was performed after confirming the SNS
email subscription. Both the failure and recovery notifications
were successfully received.

### Incident Timeline

The following measurements correspond to the second experiment.

All timestamps are expressed in local French time (UTC+1).

| Event | Timestamp |
|---|---|
| Directory stopped | 18:07:15 |
| CloudWatch entered ALARM | 18:10:08 |
| Service restarted | 18:10:39 |
| Directory listening again | 18:10:40 |
| CloudWatch returned to OK | 18:12:08 |

### Measured Performance

| Indicator | Observed value |
|---|---:|
| Failure detection delay | Approx. 173.6 s |
| Application downtime | Approx. 205 s |
| Recovery detection delay | Approx. 88.6 s |
| Duration of the ALARM state | 120 s |

The failure detection delay reflects the one-minute sampling
interval, the requirement for two unhealthy datapoints and
the CloudWatch metric evaluation process.

These values describe one controlled incident. They are not
statistical averages and should not be interpreted as a
production availability guarantee.

### Availability Metrics

The graph below shows the availability measurements collected
during the experiments.

![CloudWatch availability metrics](docs/screenshots/07-cloudwatch-metrics.png)

The drops from 1 to 0 correspond to periods when the directory
service was unavailable.

### Reproduce the Failure Simulation

From an administrative SSM session:

```bash
sudo systemctl stop p2p-directory
date -u
```

Check that the monitoring timer remains active:

```bash
sudo systemctl is-active p2p-health.timer
```

From the local project directory, monitor the alarm:

```bash
aws cloudwatch describe-alarms \
  --alarm-names "$(terraform -chdir=infra output -raw alarm_name)" \
  --query 'MetricAlarms[].{State:StateValue,Reason:StateReason}' \
  --region eu-west-3
```

Once the alarm enters the ALARM state, restart the service:

```bash
sudo systemctl start p2p-directory
date -u
```

Verify that the directory becomes available again and that
CloudWatch eventually returns to OK.

If the SNS subscription is confirmed, both state transitions
should generate email notifications.

## Continuous Integration

A GitHub Actions workflow is configured to validate the
application and infrastructure whenever changes are pushed
to the main branch or submitted through a pull request.

The workflow performs:

- Python unit tests.
- Terraform formatting checks.
- Terraform initialization without a remote backend.
- Terraform configuration validation.

No AWS infrastructure is provisioned during these checks,
and no AWS credentials are required.

The initial workflow run completed successfully, including all Python tests and Terraform validation checks.

## Local Testing

The Python test suite can be executed independently of AWS:

```bash
python3 -m unittest -v
```

Terraform configuration can also be validated locally:

```bash
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra validate
```

Terraform must be initialized before running the validation.

## Repository Structure

```text
aws-secure-p2p-infrastructure/
├── .github/
│   └── workflows/
│       └── ci.yml
├── infra/
│   ├── .terraform.lock.hcl
│   ├── main.tf
│   ├── bootstrap.sh.tftpl
│   └── terraform.tfvars.example
├── docs/
│   ├── results/
│   │   └── unit-tests.txt
│   └── screenshots/
│       └── 07-cloudwatch-metrics.png
├── central.py
├── pair.py
├── protocole.py
├── transfert.py
├── certificat.py
├── health.py
├── main.py
├── test_projet.py
├── .gitignore
├── README-original.md
└── README.md
```

README-original.md contains documentation for the initial
TCP/IP application.

## Limitations

The current architecture is intended for experimentation
and learning rather than production deployment.

The directory relies on a single EC2 instance, which represents
a single point of failure. Its file index is stored in memory,
while user accounts persist in a local SQLite database.

After restarting the directory, peers must reconnect and
republish their catalogues. Destroying the instance and its
associated storage removes the account database.

Direct peer-to-peer communication is not encrypted, and
advertised peer addresses are not authenticated. The current
implementation assumes a trusted network environment.

Other limitations include:

- File transfers tested on a single physical machine.
- Administrative IAM permissions that could be further restricted.
- No automatic failover or multi-instance directory deployment.
- No production-scale performance or load testing.
- The original graphical interface remains limited to local use.

## Future Work

The next stage of the project could address several of these
limitations by introducing encrypted peer-to-peer communication,
stronger peer identity verification and persistent external storage.

A highly available directory architecture would also make it
possible to evaluate failover behaviour across multiple instances.

Further improvements include more restrictive IAM policies,
infrastructure security scanning, distributed network testing
and additional operational metrics.

## Infrastructure Cleanup

Cloud resources should be removed once the experiments are
complete to avoid unnecessary AWS charges.

```bash
cd infra
terraform destroy
```

Review the destruction plan before confirming.

Do not delete the Terraform state file before destroying the
infrastructure.

Terraform state files, private keys, credentials, personal
configuration files and local databases must remain outside
the public repository.

## Author

Xuxin GUO

Master's degree in Computer Science
Network and Systems Engineering (IRS)
Université Paris-Saclay

Areas of interest: Cloud Engineering, Telecommunications,
Network Infrastructure and Cybersecurity.
