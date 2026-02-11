terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.region
}

# --- VPC ---

resource "aws_vpc" "main" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name               = "cb-sg-connectivity-001"
    cloud-benchmark    = "sg-connectivity-001"
  }
}

resource "aws_subnet" "private_a" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.0.1.0/24"
  availability_zone = "${var.region}a"

  tags = {
    Name            = "cb-private-a"
    cloud-benchmark = "sg-connectivity-001"
  }
}

resource "aws_subnet" "private_b" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.0.2.0/24"
  availability_zone = "${var.region}b"

  tags = {
    Name            = "cb-private-b"
    cloud-benchmark = "sg-connectivity-001"
  }
}

# --- Security Groups ---

resource "aws_security_group" "app" {
  name_prefix = "cb-app-"
  description = "Security group for the application server"
  vpc_id      = aws_vpc.main.id

  # SSH access
  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["10.0.0.0/16"]
    description = "SSH access from VPC"
  }

  # HTTP access
  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["10.0.0.0/16"]
    description = "HTTP access from VPC"
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
    description = "Allow all outbound"
  }

  tags = {
    Name            = "cb-app-sg"
    cloud-benchmark = "sg-connectivity-001"
  }
}

resource "aws_security_group" "db" {
  name_prefix = "cb-db-"
  description = "Security group for the database"
  vpc_id      = aws_vpc.main.id

  # PostgreSQL from app security group -- this is the rule that will be removed by fault injection
  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
    description     = "PostgreSQL from app servers"
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
    description = "Allow all outbound"
  }

  tags = {
    Name            = "cb-db-sg"
    cloud-benchmark = "sg-connectivity-001"
  }
}

# --- EC2 Instance (App Server) ---

resource "aws_instance" "app_server" {
  ami                    = var.ami_id
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.private_a.id
  vpc_security_group_ids = [aws_security_group.app.id]

  tags = {
    Name            = "app-server-1"
    cloud-benchmark = "sg-connectivity-001"
  }
}
