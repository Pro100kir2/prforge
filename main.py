#!/usr/bin/env python3
"""
Main entry point for Git automation script.
Automates Git workflow including branch creation, commit, push, PR creation, and monitoring.
"""

import argparse
import sys
from pathlib import Path

# Add src directory to path
sys.path.insert(0, str(Path(__file__).parent / 'src'))

from src.logger import Logger
from src.orchestrator import Orchestrator
from src.error_handler import UserCancelledError


def parse_arguments() -> argparse.Namespace:
    """
    Parse command line arguments.
    
    Returns:
        Parsed arguments namespace.
    """
    parser = argparse.ArgumentParser(
        description='Автоматизация Git workflow: создание ветки, коммит, push, PR и мониторинг',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры использования:
  # Запуск в интерактивном режиме (по умолчанию)
  python main.py
  
  # Автоматический режим без подтверждений (кроме удаления веток)
  python main.py --auto
  
  # Автоматический режим с автоматическим удалением веток
  python main.py --auto --auto-delete-branches
  
  # Dry-run режим (показать действия без выполнения)
  python main.py --dry-run
  
  # Кастомное название ветки
  python main.py --branch-name feat/my-custom-feature
  
  # Кастомное сообщение коммита
  python main.py --commit-message "feat: добавить новую функцию"
  
  # Подробное логирование
  python main.py --verbose
        """
    )
    
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Показать действия без выполнения (dry-run режим)'
    )
    
    parser.add_argument(
        '--auto',
        action='store_true',
        help='Автоматический режим без подтверждений (кроме удаления веток)'
    )
    
    parser.add_argument(
        '--branch-name',
        type=str,
        help='Кастомное название ветки'
    )
    
    parser.add_argument(
        '--commit-message',
        type=str,
        help='Кастомное сообщение коммита'
    )
    
    parser.add_argument(
        '--create-pr',
        action='store_true',
        help='Автоматически создать Pull Request после push'
    )
    
    parser.add_argument(
        '--amend',
        action='store_true',
        help='Amend последний коммит вместо создания нового'
    )
    
    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Подробное логирование (DEBUG уровень)'
    )
    
    parser.add_argument(
        '--log-dir',
        type=str,
        default=None,
        help='Директория для лог файлов (по умолчанию: только консоль)'
    )
    
    parser.add_argument(
        '--auto-delete-branches',
        action='store_true',
        help='Автоматически удалять ветки без подтверждения'
    )
    
    return parser.parse_args()


def main() -> int:
    """
    Main entry point.
    
    Returns:
        Exit code (0 for success, 1 for failure).
    """
    # Parse arguments
    args = parse_arguments()
    
    # Initialize logger
    log_dir = Path(args.log_dir) if args.log_dir else None
    logger = Logger(log_dir=log_dir, verbose=args.verbose)
    
    logger.step("Запуск Git Automation Script")
    
    # Log configuration
    logger.debug(f"Dry-run: {args.dry_run}")
    logger.debug(f"Auto mode: {args.auto}")
    logger.debug(f"Auto-delete branches: {args.auto_delete_branches}")
    logger.debug(f"Custom branch name: {args.branch_name}")
    logger.debug(f"Custom commit message: {args.commit_message}")
    
    # Initialize orchestrator
    orchestrator = Orchestrator(
        logger=logger,
        dry_run=args.dry_run,
        interactive=not args.auto,  # Default is interactive, --auto makes it non-interactive
        create_pr=args.create_pr,
        amend=args.amend,
        custom_branch_name=args.branch_name,
        custom_commit_message=args.commit_message,
        auto_delete_branches=args.auto_delete_branches
    )
    
    # Run workflow
    try:
        success = orchestrator.run()
        
        if success:
            logger.success("Workflow успешно завершен")
            return 0
        else:
            logger.info("Workflow завершен")
            return 0
            
    except UserCancelledError as e:
        logger.info(f"Workflow отменен пользователем: {e}")
        return 0
    except KeyboardInterrupt:
        logger.warning("Прервано пользователем")
        return 130
    except Exception as e:
        logger.error(f"Неожиданная ошибка: {e}", exc_info=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
