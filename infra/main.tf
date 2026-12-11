terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}
provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "m2-irs-p2p" }
  }
}
variable "region" {
  type    = string
  default = "eu-west-3"
}
variable "email" {
  type = string
}
data "aws_ssm_parameter" "ami" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}
resource "aws_vpc" "lab" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
}
resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.lab.id
  cidr_block              = "10.0.1.0/24"
  map_public_ip_on_launch = true
}
resource "aws_internet_gateway" "lab" {
  vpc_id = aws_vpc.lab.id
}
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.lab.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.lab.id
  }
}
resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}
# No inbound access; SSM and AWS API calls use outbound HTTPS.
resource "aws_security_group" "directory" {
  name_prefix = "p2p-directory-"
  vpc_id      = aws_vpc.lab.id
  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
resource "aws_iam_role" "directory" {
  name_prefix        = "p2p-directory-"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }] })
}
resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.directory.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
# Limit metric publication to the application namespace.
resource "aws_iam_role_policy" "metrics" {
  role   = aws_iam_role.directory.name
  policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = "cloudwatch:PutMetricData", Resource = "*", Condition = { StringEquals = { "cloudwatch:namespace" = "IRS/P2P" } } }] })
}
resource "aws_iam_instance_profile" "directory" {
  name_prefix = "p2p-directory-"
  role        = aws_iam_role.directory.name
}
resource "aws_instance" "directory" {
  ami                    = data.aws_ssm_parameter.ami.value
  instance_type          = "t3.micro"
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.directory.id]
  iam_instance_profile   = aws_iam_instance_profile.directory.name
  # Compress the bootstrap and embedded sources to fit the EC2 user-data limit.
  user_data_base64            = base64gzip(templatefile("${path.module}/bootstrap.sh.tftpl", { sources = { for f in ["central.py", "protocole.py", "certificat.py", "health.py"] : f => filebase64("${path.module}/../${f}") }, region = var.region, metric_id = aws_vpc.lab.id }))
  user_data_replace_on_change = true
  metadata_options {
    http_tokens = "required"
  }
  root_block_device {
    encrypted             = true
    volume_size           = 8
    volume_type           = "gp3"
    delete_on_termination = true
  }
  depends_on = [aws_route_table_association.public, aws_iam_role_policy_attachment.ssm, aws_iam_role_policy.metrics]
}
resource "aws_sns_topic" "alerts" {
  name_prefix = "p2p-alerts-"
}
resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.email
}
# Require two breaching periods before raising an application alarm.
resource "aws_cloudwatch_metric_alarm" "health" {
  alarm_name          = "p2p-directory-${aws_vpc.lab.id}"
  namespace           = "IRS/P2P"
  metric_name         = "DirectoryHealthy"
  dimensions          = { Lab = aws_vpc.lab.id }
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 2
  datapoints_to_alarm = 2
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
output "instance_id" { value = aws_instance.directory.id }
output "alarm_name" { value = aws_cloudwatch_metric_alarm.health.alarm_name }
