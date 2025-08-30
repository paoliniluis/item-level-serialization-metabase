#!/usr/bin/env python3
"""
Entity Dependency Extractor and Importer

This script extracts a single entity and all its dependencies from a Metabase YAML dump,
and optionally imports them into another Metabase instance.

Usage:
    python extract_entity.py <entity_id> [output_dir] --source-metabase-instance <url> --source-metabase-api-key <key> [--destination-metabase-instance <url> --destination-metabase-api-key <key>]

Example:
    python extract_entity.py 7B_VAJ6NZzUFhwUjJ0Nro extracted_entity --source-metabase-instance localhost:3001 --source-metabase-api-key mb_zHjISAVmcfmvtTVlorDqoleNd+pxrEv4UAeotVY/rLY= --destination-metabase-instance localhost:3002 --destination-metabase-api-key mb_dCAYbaiCqWtEu19pXutVrN793DpHc0oKwSUWJROgV1s=
"""

import os
import sys
import yaml
import shutil
import requests
import tempfile
import tarfile
import warnings
import contextlib
from pathlib import Path
from typing import Set, Dict, List, Optional, Tuple
import argparse
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

# Suppress all warnings during YAML parsing
warnings.filterwarnings("ignore")

# Configure PyYAML to handle custom tags silently
class SilentSafeLoader(yaml.SafeLoader):
    """A YAML loader that silently ignores unknown tags."""
    def construct_undefined(self, node):
        return None

# Register the silent loader for unknown tags
SilentSafeLoader.add_constructor(None, SilentSafeLoader.construct_undefined)


def safe_yaml_load(file_path: Path) -> Optional[dict]:
    """Safely load YAML file with suppressed warnings and proper error handling."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            # Suppress stderr during YAML parsing to hide warnings
            with contextlib.redirect_stderr(open(os.devnull, 'w')):
                content = yaml.load(f, Loader=SilentSafeLoader)
                return content if isinstance(content, dict) else None
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as e:
        logger.warning(f"Failed to load YAML file {file_path}: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error loading YAML file {file_path}: {e}")
        return None


class EntityExtractor:
    def __init__(self, dump_dir: str = "dump"):
        self.dump_dir = Path(dump_dir)
        self.entity_files: Dict[str, Path] = {}
        self.collection_cache: Dict[str, Path] = {}  # Cache for collection lookups
        
    def scan_all_entities(self) -> None:
        """Scan all YAML files to build a mapping of entity_id to file path."""
        logger.info("Scanning for all entities...")
        
        # Scan collections
        collections_dir = self.dump_dir / "collections"
        if collections_dir.exists():
            for yaml_file in collections_dir.rglob("*.yaml"):
                self._scan_file_for_entities(yaml_file)
        
        logger.info(f"Found {len(self.entity_files)} entities")
    
    def _scan_file_for_entities(self, file_path: Path) -> None:
        """Scan a single YAML file for entity_id fields."""
        content = safe_yaml_load(file_path)
        
        if content and 'entity_id' in content:
            entity_id = content['entity_id']
            if entity_id:
                self.entity_files[entity_id] = file_path
    
    def _find_collection_by_id(self, collection_id: str) -> Optional[Path]:
        """Find a collection file by its entity_id using cached lookups."""
        if collection_id in self.collection_cache:
            return self.collection_cache[collection_id]
        
        for yaml_file in self.dump_dir.rglob("*.yaml"):
            yaml_content = safe_yaml_load(yaml_file)
            if yaml_content and yaml_content.get('entity_id') == collection_id:
                self.collection_cache[collection_id] = yaml_file
                return yaml_file
        
        return None
    
    def find_entity_dependencies(self, entity_id: str) -> Set[str]:
        """Find all dependencies for a given entity."""
        dependencies = set()
        
        if entity_id not in self.entity_files:
            logger.warning(f"Entity {entity_id} not found")
            return dependencies
        
        file_path = self.entity_files[entity_id]
        dependencies.add(entity_id)
        
        # Add all parent collection files that contain this entity
        parent_collections = self._find_all_parent_collections(file_path)
        dependencies.update(parent_collections)
        
        # Include all collection files found in the directory structure
        structure_collections = self._find_collections_from_structure()
        dependencies.update(structure_collections)
        
        content = safe_yaml_load(file_path)
        if content:
            # Recursively find dependencies
            self._find_dependencies_recursive(content, dependencies)
        
        return dependencies
    
    def _find_all_parent_collections(self, entity_file: Path) -> Set[str]:
        """Recursively find all parent collection files for a given entity."""
        parent_collections = set()
        
        content = safe_yaml_load(entity_file)
        if content and 'collection_id' in content:
            collection_id = content['collection_id']
            collection_file = self._find_collection_by_id(collection_id)
            
            if collection_file:
                # Add this collection
                parent_collections.add(f"collection_{collection_file.stem}")
                
                # Recursively find parent collections of this collection
                parent_collections.update(self._find_all_parent_collections(collection_file))
        
        return parent_collections
    
    def _find_collections_from_structure(self) -> Set[str]:
        """Find all collection files from the directory structure."""
        structure_collections = set()
        
        # Look for collection directories in the collections folder
        collections_dir = self.dump_dir / "collections"
        if collections_dir.exists():
            for item in collections_dir.iterdir():
                if item.is_dir() and (item.name.endswith('_automatically_generated_dashboards') or 
                                     item.name.endswith('_examples')):
                    # This looks like a collection directory
                    collection_name = item.name
                    collection_id = collection_name.split('_')[0]  # Extract the ID part
                    
                    # Look for collection files in this directory
                    for yaml_file in item.rglob("*.yaml"):
                        yaml_content = safe_yaml_load(yaml_file)
                        if yaml_content and yaml_content.get('entity_id') == collection_id:
                            structure_collections.add(f"collection_{yaml_file.stem}")
                            break
        
        return structure_collections
    
    def _find_dependencies_recursive(self, obj, dependencies: Set[str]) -> None:
        """Recursively search for entity dependencies in YAML content."""
        if isinstance(obj, dict):
            # Check for card_id in dashcards
            if 'card_id' in obj and obj['card_id']:
                card_id = obj['card_id']
                if card_id in self.entity_files:
                    dependencies.add(card_id)
                    # Recursively check the card's dependencies
                    card_file = self.entity_files[card_id]
                    card_content = safe_yaml_load(card_file)
                    if card_content:
                        self._find_dependencies_recursive(card_content, dependencies)
            
            # Recursively check all values
            for value in obj.values():
                self._find_dependencies_recursive(value, dependencies)
                
        elif isinstance(obj, list):
            for item in obj:
                self._find_dependencies_recursive(item, dependencies)
    
    def extract_entity_tree(self, entity_id: str, output_dir: str) -> int:
        """Extract the entity and all its dependencies to the output directory."""
        logger.info(f"Extracting entity {entity_id} and dependencies...")
        
        # Find all dependencies
        dependencies = self.find_entity_dependencies(entity_id)
        logger.info(f"Found {len(dependencies)} entities to extract")
        
        # Create output directory
        output_path = Path(output_dir)
        try:
            output_path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            logger.error(f"Failed to create output directory {output_dir}: {e}")
            return 0
        
        # Copy all dependency files maintaining structure
        copied_files = []
        for dep_entity_id in dependencies:
            try:
                if dep_entity_id in self.entity_files:
                    source_file = self.entity_files[dep_entity_id]
                    
                    # Calculate relative path from dump directory
                    rel_path = source_file.relative_to(self.dump_dir)
                    dest_file = output_path / rel_path
                    
                    # Create destination directory
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    
                    # Copy file
                    shutil.copy2(source_file, dest_file)
                    copied_files.append(dest_file)
                    logger.info(f"Copied: {rel_path}")
                elif dep_entity_id.startswith("collection_"):
                    # This is a collection file
                    collection_name = dep_entity_id.replace("collection_", "")
                    # Find the collection file
                    for yaml_file in self.dump_dir.rglob("*.yaml"):
                        if yaml_file.stem == collection_name:
                            rel_path = yaml_file.relative_to(self.dump_dir)
                            dest_file = output_path / rel_path
                            
                            # Create destination directory
                            dest_file.parent.mkdir(parents=True, exist_ok=True)
                            
                            # Copy file
                            shutil.copy2(yaml_file, dest_file)
                            copied_files.append(dest_file)
                            logger.info(f"Copied: {rel_path}")
                            break
            except (OSError, shutil.Error) as e:
                logger.error(f"Failed to copy file for entity {dep_entity_id}: {e}")
                continue
        
        # Also copy the settings.yaml file if it exists
        settings_file = self.dump_dir / "settings.yaml"
        if settings_file.exists():
            try:
                shutil.copy2(settings_file, output_path / "settings.yaml")
                logger.info("Copied: settings.yaml")
            except (OSError, shutil.Error) as e:
                logger.warning(f"Failed to copy settings.yaml: {e}")
        
        logger.info(f"\nExtraction complete! {len(copied_files)} files copied to {output_dir}")
        
        # Print dependency tree
        logger.info("\nDependency tree:")
        self._print_dependency_tree(entity_id, dependencies, output_path)
        
        return len(copied_files)
    
    def _print_dependency_tree(self, root_entity: str, dependencies: Set[str], output_path: Path) -> None:
        """Print a tree representation of the dependencies."""
        logger.info(f"└── {root_entity}")
        
        for dep_entity_id in sorted(dependencies):
            if dep_entity_id != root_entity:
                try:
                    if dep_entity_id in self.entity_files:
                        rel_path = self.entity_files[dep_entity_id].relative_to(self.dump_dir)
                        logger.info(f"    └── {dep_entity_id} ({rel_path})")
                    elif dep_entity_id.startswith("collection_"):
                        collection_name = dep_entity_id.replace("collection_", "")
                        logger.info(f"    └── {dep_entity_id} (collection file)")
                    else:
                        logger.info(f"    └── {dep_entity_id} (not found)")
                except Exception as e:
                    logger.warning(f"Error printing dependency {dep_entity_id}: {e}")


def download_metabase_data(metabase_url: str, api_key: str, output_file: str) -> bool:
    """Download Metabase data from the API."""
    logger.info(f"Downloading data from {metabase_url}...")
    
    url = f"http://{metabase_url}/api/ee/serialization/export?settings=false&data_model=false"
    headers = {'x-api-key': api_key}
    
    try:
        response = requests.post(url, headers=headers, stream=True, timeout=300)
        response.raise_for_status()
        
        with open(output_file, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        
        logger.info(f"Download completed: {output_file}")
        return True
        
    except requests.exceptions.Timeout:
        logger.error("Download timed out")
        return False
    except requests.exceptions.RequestException as e:
        logger.error(f"Error downloading data: {e}")
        return False
    except OSError as e:
        logger.error(f"Error writing to file {output_file}: {e}")
        return False


def extract_tgz_file(tgz_file: str, extract_dir: str) -> bool:
    """Extract a .tgz file to the specified directory."""
    logger.info(f"Extracting {tgz_file}...")
    
    try:
        with tarfile.open(tgz_file, 'r:gz') as tar:
            tar.extractall(path=extract_dir)
        
        logger.info(f"Extraction completed to {extract_dir}")
        return True
        
    except (tarfile.TarError, OSError) as e:
        logger.error(f"Error extracting file: {e}")
        return False


def create_tgz_archive(source_dir: str, output_file: str) -> bool:
    """Create a .tgz archive from the source directory."""
    logger.info(f"Creating archive {output_file}...")
    
    try:
        with tarfile.open(output_file, 'w:gz') as tar:
            tar.add(source_dir, arcname=os.path.basename(source_dir))
        
        logger.info(f"Archive created: {output_file}")
        return True
        
    except (tarfile.TarError, OSError) as e:
        logger.error(f"Error creating archive: {e}")
        return False


def import_metabase_data(metabase_url: str, api_key: str, archive_file: str) -> bool:
    """Import Metabase data to the API."""
    logger.info(f"Importing data to {metabase_url}...")
    
    url = f"http://{metabase_url}/api/ee/serialization/import"
    headers = {'x-api-key': api_key}
    
    try:
        with open(archive_file, 'rb') as f:
            files = {'file': (os.path.basename(archive_file), f, 'application/gzip')}
            response = requests.post(url, headers=headers, files=files, timeout=300)
        
        response.raise_for_status()
        
        logger.info(f"Import completed successfully!")
        logger.info(f"Response: {response.text}")
        return True
        
    except requests.exceptions.Timeout:
        logger.error("Import timed out")
        return False
    except requests.exceptions.RequestException as e:
        logger.error(f"Error importing data: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response text: {e.response.text}")
        return False
    except OSError as e:
        logger.error(f"Error reading archive file {archive_file}: {e}")
        return False


def validate_entity_id(entity_id: str) -> bool:
    """Validate entity ID format."""
    if not entity_id or not isinstance(entity_id, str):
        return False
    # Basic validation - entity IDs are typically alphanumeric with hyphens/underscores
    return bool(entity_id.strip() and all(c.isalnum() or c in '-_' for c in entity_id))


def main():
    parser = argparse.ArgumentParser(description="Extract entity and dependencies from Metabase YAML dump and optionally import to another instance")
    parser.add_argument("entity_id", help="The entity ID to extract")
    parser.add_argument("output_dir", nargs="?", default="extracted_entity", 
                       help="Output directory (default: extracted_entity)")
    parser.add_argument("--source-metabase-instance", required=True,
                       help="Source Metabase instance URL (e.g., localhost:3001)")
    parser.add_argument("--source-metabase-api-key", required=True,
                       help="Source Metabase API key")
    parser.add_argument("--destination-metabase-instance",
                       help="Destination Metabase instance URL (e.g., localhost:3002)")
    parser.add_argument("--destination-metabase-api-key",
                       help="Destination Metabase API key")
    parser.add_argument("--keep-temp", action="store_true",
                       help="Keep temporary files (for debugging)")
    parser.add_argument("--verbose", "-v", action="store_true",
                       help="Enable verbose logging")
    
    args = parser.parse_args()
    
    # Set logging level
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Validate entity_id
    if not validate_entity_id(args.entity_id):
        logger.error("Invalid entity_id format")
        sys.exit(1)
    
    # Validate destination arguments
    if args.destination_metabase_instance and not args.destination_metabase_api_key:
        logger.error("--destination-metabase-api-key is required when --destination-metabase-instance is provided")
        sys.exit(1)
    if args.destination_metabase_api_key and not args.destination_metabase_instance:
        logger.error("--destination-metabase-instance is required when --destination-metabase-api-key is provided")
        sys.exit(1)
    
    # Create temporary directory for processing
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        
        try:
            # Step 1: Download data from Metabase
            tgz_file = temp_path / "metabase_data.tgz"
            if not download_metabase_data(args.source_metabase_instance, args.source_metabase_api_key, str(tgz_file)):
                logger.error("Failed to download data. Exiting.")
                sys.exit(1)
            
            # Step 2: Extract the downloaded data
            extract_dir = temp_path / "extracted_data"
            if not extract_tgz_file(str(tgz_file), str(extract_dir)):
                logger.error("Failed to extract data. Exiting.")
                sys.exit(1)
            
            # Find the actual data directory (it might be nested)
            data_dir = None
            for item in extract_dir.iterdir():
                if item.is_dir():
                    # Look for collections directory
                    if (item / "collections").exists():
                        data_dir = item
                        break
            
            if not data_dir:
                logger.error("Could not find valid data directory in extracted files. Exiting.")
                sys.exit(1)
            
            # Step 3: Extract entity and dependencies
            extractor = EntityExtractor(str(data_dir))
            extractor.scan_all_entities()
            
            # Create output directory
            output_path = Path(args.output_dir)
            try:
                output_path.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                logger.error(f"Failed to create output directory: {e}")
                sys.exit(1)
            
            # Extract the entity
            files_copied = extractor.extract_entity_tree(args.entity_id, str(output_path))
            
            if files_copied == 0:
                logger.error("No files were extracted. Exiting.")
                sys.exit(1)
            
            # Step 4: Create compressed archive
            archive_name = f"{args.entity_id}_extracted.tgz"
            if not create_tgz_archive(str(output_path), archive_name):
                logger.error("Failed to create archive. Exiting.")
                sys.exit(1)
            
            # Step 5: Import to destination instance (if specified)
            if args.destination_metabase_instance and args.destination_metabase_api_key:
                logger.info(f"\n🔄 Importing to destination instance: {args.destination_metabase_instance}")
                if not import_metabase_data(args.destination_metabase_instance, args.destination_metabase_api_key, archive_name):
                    logger.error("Failed to import data. Exiting.")
                    sys.exit(1)
                logger.info("✅ Import completed successfully!")
            else:
                logger.info(f"\n📦 Archive created: {archive_name}")
                logger.info("💡 To import to another instance, use --destination-metabase-instance and --destination-metabase-api-key")
            
            # Step 6: Clean up (unless --keep-temp is specified)
            if not args.keep_temp:
                logger.info("Cleaning up temporary files...")
                try:
                    shutil.rmtree(output_path)
                    logger.info("Temporary files cleaned up.")
                except OSError as e:
                    logger.warning(f"Failed to clean up temporary files: {e}")
            else:
                logger.info(f"Temporary files kept in: {output_path}")
            
            logger.info(f"\n✅ Extraction completed successfully!")
            logger.info(f"📦 Archive created: {archive_name}")
            logger.info(f"📊 Files extracted: {files_copied}")
            
        except KeyboardInterrupt:
            logger.info("\nOperation cancelled by user")
            sys.exit(1)
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
            sys.exit(1)


if __name__ == "__main__":
    main()
