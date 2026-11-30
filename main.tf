# Azure Provider source and version being used
terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "=5.0.0"
    }
  }
}

# Configure the Microsoft Azure Provider
provider "azurerm" {
  features {}
  subscription_id = var.subscription_id
}

variable "subscription_id" {
  type = string
}

# Create a resource group
resource "azurerm_resource_group" "rg-1" {
  name     = "rg-1-masterlinux"
  location = "East US 2"
}

# Create a virtual network within the resource group
resource "azurerm_virtual_network" "vnet-1" {
  name                = "vnet-1-masterlinux"
  resource_group_name = azurerm_resource_group.rg-1.name
  location            = azurerm_resource_group.rg-1.location
  address_space       = ["10.0.0.0/16"]
}


# Create the Linux server subnet
resource "azurerm_subnet" "subnet1" {
  name                 = "snet-linux"
  resource_group_name  = azurerm_resource_group.rg-1.name
  virtual_network_name = azurerm_virtual_network.vnet-1.name
  address_prefixes     = ["10.0.1.0/24"]

  # Temporary lab convenience for outbound internet access
  default_outbound_access_enabled = true
}

# Network security group
resource "azurerm_network_security_group" "nsg1" {
  name                = "nsg-linux"
  location            = azurerm_resource_group.rg-1.location
  resource_group_name = azurerm_resource_group.rg-1.name

  security_rule {
    name                       = "Allow-SSH-VNet"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = "VirtualNetwork"
    destination_address_prefix = "*"
  }

  dynamic "security_rule" {
    for_each = var.enable_ssh_jump ? [1] : []

    content {
      name                       = "Allow-SSH-MyIP"
      priority                   = 110
      direction                  = "Inbound"
      access                     = "Allow"
      protocol                   = "Tcp"
      source_port_range          = "*"
      destination_port_range     = "22"
      source_address_prefix      = var.ssh_source_cidr
      destination_address_prefix = "*"
    }
  }
}

# Associate NSG with Linux subnet
resource "azurerm_subnet_network_security_group_association" "nsg_association" {
  subnet_id                 = azurerm_subnet.subnet1.id
  network_security_group_id = azurerm_network_security_group.nsg1.id
}

# Network interface
resource "azurerm_network_interface" "nic" {
  name                = "nic-rhel-01"
  location            = azurerm_resource_group.rg-1.location
  resource_group_name = azurerm_resource_group.rg-1.name

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.subnet1.id
    private_ip_address_allocation = "Dynamic"
  }
}

# RHEL 9 virtual machine
resource "azurerm_linux_virtual_machine" "rhel01" {
  name                = "rhel-01"
  resource_group_name = azurerm_resource_group.rg-1.name
  location            = azurerm_resource_group.rg-1.location
  size                = "Standard_B2s"

  admin_username                  = "azureuser"
  disable_password_authentication = true

  network_interface_ids = [
    azurerm_network_interface.nic.id
  ]

  admin_ssh_key {
    username   = "azureuser"
    public_key = file(pathexpand("~/.ssh/azure-linux-admin.pub"))
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Standard_LRS"
    disk_size_gb         = 64
  }

  source_image_reference {
    publisher = "RedHat"
    offer     = "RHEL"
    sku       = "9-lvm-gen2"
    version   = "latest"
  }
}

# Outputs
output "rhel_private_ip" {
  value = azurerm_network_interface.nic.private_ip_address
}

output "rhel_vm_name" {
  value = azurerm_linux_virtual_machine.rhel01.name
}






moved {
  from = azurerm_subnet.linux
  to   = azurerm_subnet.subnet1
}

moved {
  from = azurerm_network_interface.rhel01
  to   = azurerm_network_interface.nic
}


# ==================================================================
# RHEL-02 - Linux Client / Troubleshooting VM
# ==================================================================

# Network interface for RHEL-02
resource "azurerm_network_interface" "nic_rhel02" {
  name                = "nic-rhel-02"
  location            = azurerm_resource_group.rg-1.location
  resource_group_name = azurerm_resource_group.rg-1.name

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.subnet1.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = var.enable_ssh_jump ? azurerm_public_ip.rhel02_ssh[0].id : null
  }
}

# RHEL 9 Client VM
resource "azurerm_linux_virtual_machine" "rhel02" {
  name                = "rhel-02"
  resource_group_name = azurerm_resource_group.rg-1.name
  location            = azurerm_resource_group.rg-1.location
  size                = "Standard_B1ms"

  admin_username                  = "azureuser"
  disable_password_authentication = true

  network_interface_ids = [
    azurerm_network_interface.nic_rhel02.id
  ]

  admin_ssh_key {
    username   = "azureuser"
    public_key = file(pathexpand("~/.ssh/azure-linux-admin.pub"))
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Standard_LRS"
    disk_size_gb         = 64
  }

  source_image_reference {
    publisher = "RedHat"
    offer     = "RHEL"
    sku       = "9-lvm-gen2"
    version   = "latest"
  }
}

# RHEL-02 Outputs
output "rhel02_private_ip" {
  value = azurerm_network_interface.nic_rhel02.private_ip_address
}

output "rhel02_vm_name" {
  value = azurerm_linux_virtual_machine.rhel02.name
}


variable "enable_ssh_jump" {
  type    = bool
  default = false
}

variable "ssh_source_cidr" {
  type = string
}

#==============================================================
#Temporary
#==============================================================
resource "azurerm_public_ip" "rhel02_ssh" {
  count = var.enable_ssh_jump ? 1 : 0

  name                = "pip-rhel-02-ssh"
  resource_group_name = azurerm_resource_group.rg-1.name
  location            = azurerm_resource_group.rg-1.location

  allocation_method = "Static"
  sku               = "Standard"
}

output "rhel02_jump_public_ip" {
  value = var.enable_ssh_jump ? azurerm_public_ip.rhel02_ssh[0].ip_address : null
}